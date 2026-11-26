"""安装与调试工作台服务。

硬性规则（与现场接线/调试约束一一对应）：
- 三条直流支路 G1/G2/G3 可独立隔离、分别接入逆变器输入；每支至少两台且固件须全部 F3 才能运行，逆变器仅支持 F3；
  F2 不得进入任何运行支路。
- 接地是三支共用的前置检查：首测失败全场均不得上电；复测通过后共用条件才满足；复测未通过两种安排都不得上电。
- 替换 G2 中 F2 的 F3 模组次日到场；替换后须重新绑定实际位置，并重做受影响支路的测试（旧回执 voided）。
- 业主按已验收支路签收；退回/撤销 G1 不能撤销 G3 已生效的验收（局部范围，不整项目回滚）。
- 带载回执保存各功率阶梯读数与中止原因，售后可据此区分现场范围。
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import models
from ..enums import (
    AcceptanceStatus,
    BindingState,
    BranchStatus,
    CommissionStep,
    GroundingStatus,
    ModuleModel,
    NotificationScope,
    PowerEventKind,
    StepResult,
)
from . import audit
from .errors import BusinessRuleError, NotFoundError

STEP_ORDER: list[str] = [s.value for s in CommissionStep]
STEP_LABEL = {
    CommissionStep.insulation.value: "绝缘",
    CommissionStep.comm.value: "通讯",
    CommissionStep.low_power.value: "低功率",
    CommissionStep.load.value: "带载",
}


# ---------- 基础查询 ----------

def _get_project(db: Session, project_no: str) -> models.SiteProject:
    project = db.scalar(select(models.SiteProject).where(models.SiteProject.project_no == project_no))
    if not project:
        raise NotFoundError(f"项目 {project_no} 不存在")
    return project


def _get_branch(db: Session, project: models.SiteProject, branch_code: str) -> models.DcBranch:
    branch = db.scalar(
        select(models.DcBranch).where(
            models.DcBranch.project_id == project.id,
            models.DcBranch.branch_code == branch_code,
        )
    )
    if not branch:
        raise NotFoundError(f"项目 {project.project_no} 下支路 {branch_code} 不存在")
    return branch


def _get_module(db: Session, serial_no: str) -> models.SiteModule:
    module = db.scalar(select(models.SiteModule).where(models.SiteModule.serial_no == serial_no))
    if not module:
        raise NotFoundError(f"模组 {serial_no} 未登记")
    return module


def active_bindings(db: Session, branch: models.DcBranch) -> list[models.InstallBinding]:
    return db.scalars(
        select(models.InstallBinding)
        .where(
            models.InstallBinding.branch_id == branch.id,
            models.InstallBinding.state == BindingState.active.value,
        )
        .order_by(models.InstallBinding.slot_no)
    ).all()


def active_f3_count(db: Session, branch: models.DcBranch) -> int:
    return db.scalar(
        select(func.count())
        .select_from(models.InstallBinding)
        .where(
            models.InstallBinding.branch_id == branch.id,
            models.InstallBinding.state == BindingState.active.value,
            models.InstallBinding.module_model == ModuleModel.F3.value,
        )
    ) or 0


def grounding_passed(project: models.SiteProject) -> bool:
    return project.grounding_status == GroundingStatus.passed.value


def run_blockers(db: Session, branch: models.DcBranch) -> list[str]:
    """支路本体运行门禁：至少两台、固件全部 F3（F2 不得进入运行支路）。"""
    blockers: list[str] = []
    bindings = active_bindings(db, branch)
    if len(bindings) < branch.min_modules:
        blockers.append(
            f"支路 {branch.branch_code} 仅绑定 {len(bindings)} 台，低于最少 {branch.min_modules} 台"
        )
    bad = [b for b in bindings if b.module_model != ModuleModel.F3.value]
    if bad:
        detail = "、".join(f"{b.module_serial}({b.module_model})" for b in bad)
        blockers.append(
            f"支路 {branch.branch_code} 含非 F3 固件：{detail}；逆变器仅支持 F3，F2 不得进入任何运行支路"
        )
    return blockers


def energization_blockers(db: Session, project: models.SiteProject, branch: models.DcBranch) -> list[str]:
    """上电/调试前置：共用接地合格 + 支路未锁定 + 支路本体门禁。"""
    blockers: list[str] = []
    if not grounding_passed(project):
        if project.grounding_status == GroundingStatus.first_failed.value:
            blockers.append("共用接地首测失败，全场均不得上电，等待复测")
        elif project.grounding_status == GroundingStatus.retest_failed.value:
            blockers.append("共用接地复测未通过，两种安排都不得上电")
        else:
            blockers.append("共用接地尚未检查合格，全场均不得上电")
    if branch.locked:
        blockers.append(f"支路 {branch.branch_code} 处于隔离锁定"
                        f"（{branch.lock_reason or '等待处理'}），复测/替换完成前必须保持锁定")
    blockers.extend(run_blockers(db, branch))
    return blockers


def latest_active_receipt(
    db: Session, branch: models.DcBranch, step: str
) -> models.CommissionReceipt | None:
    return db.scalar(
        select(models.CommissionReceipt)
        .where(
            models.CommissionReceipt.branch_id == branch.id,
            models.CommissionReceipt.step == step,
            models.CommissionReceipt.voided.is_(False),
        )
        .order_by(models.CommissionReceipt.id.desc())
    )


def branch_commissioned_ok(db: Session, branch: models.DcBranch) -> bool:
    """四步（绝缘/通讯/低功率/带载）最新生效回执全部合格。"""
    for step in STEP_ORDER:
        rec = latest_active_receipt(db, branch, step)
        if not rec or rec.result != StepResult.passed.value:
            return False
    return True


def active_acceptance(db: Session, branch: models.DcBranch) -> models.BranchAcceptance | None:
    return db.scalar(
        select(models.BranchAcceptance).where(
            models.BranchAcceptance.branch_id == branch.id,
            models.BranchAcceptance.status == AcceptanceStatus.accepted.value,
        )
    )


def notify(
    db: Session,
    project: models.SiteProject,
    *,
    scope: str,
    message: str,
    branch: models.DcBranch | None = None,
    audience: str = "现场/业主/见证方",
) -> models.SiteNotification:
    note = models.SiteNotification(
        project_id=project.id,
        scope=scope,
        branch_id=branch.id if branch else None,
        audience=audience,
        message=message,
    )
    db.add(note)
    return note


# ---------- 资源登记 ----------

def register_module(
    db: Session,
    *,
    user: models.User,
    project_no: str,
    serial_no: str,
    model: str,
    on_site: bool = True,
    arrives_next_day: bool = False,
    note: str = "",
) -> models.SiteModule:
    project = _get_project(db, project_no)
    existing = db.scalar(select(models.SiteModule).where(models.SiteModule.serial_no == serial_no))
    if existing:
        raise BusinessRuleError(f"模组序列号 {serial_no} 已登记，不能重复扫码登记")
    if model not in (ModuleModel.F2.value, ModuleModel.F3.value):
        raise BusinessRuleError("固件型号只能是 F2 或 F3")
    module = models.SiteModule(
        project_id=project.id, serial_no=serial_no, model=model,
        on_site=on_site, arrives_next_day=arrives_next_day, note=note,
    )
    db.add(module)
    audit.log(db, user.id, "register_site_module", "site_module", None,
              {"module": serial_no, "model": model, "on_site": on_site})
    db.flush()
    return module


def mark_module_arrived(db: Session, *, user: models.User, serial_no: str) -> models.SiteModule:
    """替换件次日到场。"""
    module = _get_module(db, serial_no)
    module.on_site = True
    module.arrives_next_day = False
    audit.log(db, user.id, "module_arrived", "site_module", module.id, {"module": serial_no})
    db.flush()
    return module


# ---------- 安装扫码绑定 ----------

def scan_binding(
    db: Session,
    *,
    user: models.User,
    project_no: str,
    branch_code: str,
    module_serial: str,
    slot_no: str,
    harness_no: str,
    protector_no: str,
    note: str = "",
) -> models.InstallBinding:
    project = _get_project(db, project_no)
    branch = _get_branch(db, project, branch_code)
    module = _get_module(db, module_serial)
    if not module.on_site:
        raise BusinessRuleError(f"模组 {module_serial} 尚未到场（替换件次日到场），不能安装绑定")
    if not (slot_no and harness_no and protector_no):
        raise BusinessRuleError("槽位、线束、保护件编号均为扫码必填项")

    # 同一模组同时只能有一个生效绑定
    dup_module = db.scalar(
        select(models.InstallBinding).where(
            models.InstallBinding.module_id == module.id,
            models.InstallBinding.state == BindingState.active.value,
        )
    )
    if dup_module:
        raise BusinessRuleError(
            f"模组 {module_serial} 已在支路 {dup_module.branch.branch_code} 槽位 {dup_module.slot_no} 生效绑定，"
            "不能重复安装；如需移位请走替换/重绑流程"
        )
    # 同一槽位同时只能有一个生效绑定
    dup_slot = db.scalar(
        select(models.InstallBinding).where(
            models.InstallBinding.branch_id == branch.id,
            models.InstallBinding.slot_no == slot_no,
            models.InstallBinding.state == BindingState.active.value,
        )
    )
    if dup_slot:
        raise BusinessRuleError(
            f"支路 {branch_code} 槽位 {slot_no} 已被 {dup_slot.module_serial} 占用"
        )

    binding = models.InstallBinding(
        branch_id=branch.id, module_id=module.id, module_serial=module_serial,
        module_model=module.model, slot_no=slot_no, harness_no=harness_no,
        protector_no=protector_no, installer_id=user.id, state=BindingState.active.value, note=note,
    )
    db.add(binding)
    if branch.status == BranchStatus.planned.value:
        branch.status = BranchStatus.installing.value
    audit.log(db, user.id, "scan_binding", "install_binding", None,
              {"branch": branch_code, "module": module_serial, "model": module.model,
               "slot": slot_no, "harness": harness_no, "protector": protector_no})
    db.flush()
    return binding


def complete_installation(
    db: Session, *, user: models.User, project_no: str, branch_code: str
) -> models.DcBranch:
    """安装完成转待调试：支路本体门禁必须满足（F2 在场则不允许转待调试）。"""
    project = _get_project(db, project_no)
    branch = _get_branch(db, project, branch_code)
    blockers = run_blockers(db, branch)
    if blockers:
        raise BusinessRuleError("安装不能收尾：" + "；".join(blockers), code="install_incomplete")
    branch.status = BranchStatus.ready.value
    audit.log(db, user.id, "complete_installation", "dc_branch", branch.id,
              {"branch": branch_code, "f3": active_f3_count(db, branch)})
    db.flush()
    return branch


def set_branch_lock(
    db: Session, *, user: models.User, project_no: str, branch_code: str,
    locked: bool, reason: str = "",
) -> models.DcBranch:
    """隔离锁定/解锁：锁定支路在全部复测前必须保持锁定、不得上电。"""
    project = _get_project(db, project_no)
    branch = _get_branch(db, project, branch_code)
    branch.locked = locked
    branch.lock_reason = reason if locked else None
    if locked and branch.status == BranchStatus.ready.value:
        branch.status = BranchStatus.locked.value
    if not locked and branch.status == BranchStatus.locked.value:
        branch.status = BranchStatus.ready.value
    audit.log(db, user.id, "set_branch_lock", "dc_branch", branch.id,
              {"branch": branch_code, "locked": locked, "reason": reason})
    db.flush()
    return branch


def replace_module(
    db: Session,
    *,
    user: models.User,
    project_no: str,
    branch_code: str,
    old_serial: str,
    new_serial: str,
    slot_no: str,
    harness_no: str,
    protector_no: str,
) -> models.InstallBinding:
    """替换模组：旧绑定失效留痕 → 重新绑定实际位置 → 受影响测试全部重做（旧回执 voided）。

    仅作用于当前支路：其他支路的绑定、回执、验收均不受影响。
    """
    project = _get_project(db, project_no)
    branch = _get_branch(db, project, branch_code)
    old = db.scalar(
        select(models.InstallBinding).where(
            models.InstallBinding.branch_id == branch.id,
            models.InstallBinding.module_serial == old_serial,
            models.InstallBinding.state == BindingState.active.value,
        )
    )
    if not old:
        raise NotFoundError(f"支路 {branch_code} 上找不到模组 {old_serial} 的生效绑定")
    new_module = _get_module(db, new_serial)
    if not new_module.on_site:
        raise BusinessRuleError(f"替换模组 {new_serial} 尚未到场，不能替换")
    if new_module.model != ModuleModel.F3.value:
        raise BusinessRuleError("替换件必须为 F3；逆变器仅支持 F3，F2 不得进入任何运行支路")

    # 1) 旧绑定失效留痕
    old.state = BindingState.superseded.value
    old.superseded_at = datetime.now(timezone.utc)
    old.note = (old.note or "") + f" | 被 {new_serial} 替换下线"

    # 2) 重新绑定实际位置
    binding = models.InstallBinding(
        branch_id=branch.id, module_id=new_module.id, module_serial=new_serial,
        module_model=new_module.model, slot_no=slot_no, harness_no=harness_no,
        protector_no=protector_no, installer_id=user.id,
        state=BindingState.active.value, note=f"替换 {old_serial} 后重新绑定实际位置",
    )
    db.add(binding)

    # 3) 受影响测试全部重做：该支路历史生效回执一律 voided
    voided_steps: list[str] = []
    for rec in db.scalars(
        select(models.CommissionReceipt).where(
            models.CommissionReceipt.branch_id == branch.id,
            models.CommissionReceipt.voided.is_(False),
        )
    ).all():
        rec.voided = True
        rec.voided_reason = f"模组 {old_serial} 被 {new_serial} 替换，安装位置重新绑定，须重做{STEP_LABEL.get(rec.step, rec.step)}测试"
        voided_steps.append(rec.step)

    # 4) 若该支路曾被业主验收，仅撤销本支路验收（不波及其他支路）
    acceptance = active_acceptance(db, branch)
    if acceptance:
        acceptance.status = AcceptanceStatus.revoked.value
        acceptance.revoked_at = datetime.now(timezone.utc)
        acceptance.revoke_reason = f"替换模组 {old_serial}→{new_serial}，本支路验收撤销待重新调试"

    branch.status = BranchStatus.ready.value
    audit.log(db, user.id, "replace_module", "dc_branch", branch.id,
              {"branch": branch_code, "old": old_serial, "new": new_serial,
               "slot": slot_no, "voided_steps": voided_steps,
               "acceptance_revoked": bool(acceptance)})
    db.flush()
    return binding


# ---------- 共用接地检查 ----------

def submit_grounding(
    db: Session,
    *,
    user: models.User,
    project_no: str,
    attempt: str,
    passed: bool,
    resistance_ohm: float = 0.0,
    note: str = "",
) -> models.GroundingCheck:
    project = _get_project(db, project_no)
    if attempt not in ("first", "retest"):
        raise BusinessRuleError("attempt 只能是 first 或 retest")
    if attempt == "retest" and project.grounding_status not in (
        GroundingStatus.first_failed.value,
        GroundingStatus.retest_failed.value,
    ):
        raise BusinessRuleError("只有接地首测失败后才允许提交复测")

    check = models.GroundingCheck(
        project_id=project.id, attempt=attempt, passed=passed,
        resistance_ohm=resistance_ohm, engineer_id=user.id, note=note,
    )
    db.add(check)
    if attempt == "first":
        if passed:
            project.grounding_status = GroundingStatus.passed.value
            project.grounding_passed_at = datetime.now(timezone.utc)
        else:
            project.grounding_status = GroundingStatus.first_failed.value
    else:  # retest
        if passed:
            project.grounding_status = GroundingStatus.passed.value
            project.grounding_passed_at = datetime.now(timezone.utc)
        else:
            project.grounding_status = GroundingStatus.retest_failed.value

    audit.log(db, user.id, "grounding_check", "site_project", project.id,
              {"attempt": attempt, "passed": passed, "status": project.grounding_status})
    db.flush()
    return check


# ---------- 停送电 ----------

def record_power_event(
    db: Session,
    *,
    user: models.User,
    project_no: str,
    branch_code: str,
    kind: str,
    reason: str = "",
) -> models.PowerEvent:
    project = _get_project(db, project_no)
    branch = _get_branch(db, project, branch_code)
    if kind not in (PowerEventKind.power_on.value, PowerEventKind.power_off.value):
        raise BusinessRuleError("kind 只能是 power_on 或 power_off")
    if kind == PowerEventKind.power_on.value:
        blockers = energization_blockers(db, project, branch)
        if blockers:
            raise BusinessRuleError("送电被阻止：" + "；".join(blockers), code="power_on_blocked")
    event = models.PowerEvent(
        project_id=project.id, branch_id=branch.id, kind=kind,
        operator_id=user.id, reason=reason,
    )
    db.add(event)
    audit.log(db, user.id, "power_event", "dc_branch", branch.id,
              {"branch": branch_code, "kind": kind, "reason": reason})
    db.flush()
    return event


# ---------- 四步调试回执 ----------

def submit_receipt(
    db: Session,
    *,
    user: models.User,
    project_no: str,
    branch_code: str,
    step: str,
    result: str,
    readings: dict | None = None,
    abort_reason: str | None = None,
    ladder: list[dict] | None = None,
    is_rework: bool = False,
) -> models.CommissionReceipt:
    project = _get_project(db, project_no)
    branch = _get_branch(db, project, branch_code)
    if step not in STEP_ORDER:
        raise BusinessRuleError(f"调试步骤只能是：{'/'.join(STEP_ORDER)}")
    if result not in (StepResult.passed.value, StepResult.failed.value, StepResult.aborted.value):
        raise BusinessRuleError("回执结果只能是 passed/failed/aborted")

    # 任一步骤都属于带电调试：接地共用前置、锁定、F3 门禁必须满足
    blockers = energization_blockers(db, project, branch)
    if blockers:
        raise BusinessRuleError("调试被阻止：" + "；".join(blockers), code="commission_blocked")

    if result == StepResult.aborted.value and not abort_reason:
        raise BusinessRuleError("带载中途中止必须填写中止原因，便于售后界定现场范围")
    if step == CommissionStep.load.value and not ladder:
        raise BusinessRuleError("带载回执必须保存各功率阶梯读数")

    # 步骤顺序：前一步须有生效合格回执
    idx = STEP_ORDER.index(step)
    if idx > 0:
        prev = STEP_ORDER[idx - 1]
        prev_rec = latest_active_receipt(db, branch, prev)
        if not prev_rec or prev_rec.result != StepResult.passed.value:
            raise BusinessRuleError(
                f"须先完成并通过{STEP_LABEL[prev]}步骤，才能签{STEP_LABEL[step]}回执"
            )

    receipt = models.CommissionReceipt(
        branch_id=branch.id, step=step, result=result, is_rework=is_rework,
        engineer_id=user.id, readings=readings or {}, abort_reason=abort_reason,
    )
    db.add(receipt)
    db.flush()

    if step == CommissionStep.load.value and ladder:
        for row in ladder:
            db.add(models.LoadLadderReading(
                receipt_id=receipt.id, step_no=row["step_no"],
                target_power_kw=row["target_power_kw"],
                measured_power_kw=row["measured_power_kw"],
                voltage_v=row.get("voltage_v", 0.0),
                current_a=row.get("current_a", 0.0),
                temp_c=row.get("temp_c", 0.0),
                ok=row.get("ok", True),
            ))

    if result == StepResult.passed.value:
        branch.status = BranchStatus.commissioning.value
    audit.log(db, user.id, "commission_receipt", "commission_receipt", receipt.id,
              {"branch": branch_code, "step": step, "result": result,
               "abort_reason": abort_reason, "ladder_points": len(ladder or [])})
    db.flush()
    return receipt


# ---------- 业主按支路验收 ----------

def owner_accept(
    db: Session, *, user: models.User, project_no: str, branch_code: str, note: str = ""
) -> models.BranchAcceptance:
    project = _get_project(db, project_no)
    branch = _get_branch(db, project, branch_code)
    if active_acceptance(db, branch):
        raise BusinessRuleError(f"支路 {branch_code} 已验收签收，不能重复签收")
    if not grounding_passed(project):
        raise BusinessRuleError("共用接地未合格，不具备验收条件")
    if not branch_commissioned_ok(db, branch):
        raise BusinessRuleError(
            f"支路 {branch_code} 四步调试未全部合格（或回执已因替换失效），不能验收"
        )
    acceptance = models.BranchAcceptance(
        branch_id=branch.id, status=AcceptanceStatus.accepted.value,
        accepted_capacity=active_f3_count(db, branch), owner_id=user.id, note=note,
    )
    db.add(acceptance)
    branch.status = BranchStatus.accepted.value
    audit.log(db, user.id, "owner_accept_branch", "dc_branch", branch.id,
              {"branch": branch_code, "capacity": acceptance.accepted_capacity})
    db.flush()
    return acceptance


def revoke_acceptance(
    db: Session, *, user: models.User, project_no: str, branch_code: str, reason: str
) -> models.BranchAcceptance:
    """撤销单支路验收：仅影响该支路，绝不回滚其他支路已生效验收。"""
    project = _get_project(db, project_no)
    branch = _get_branch(db, project, branch_code)
    acceptance = active_acceptance(db, branch)
    if not acceptance:
        raise NotFoundError(f"支路 {branch_code} 没有生效中的验收")
    acceptance.status = AcceptanceStatus.revoked.value
    acceptance.revoked_at = datetime.now(timezone.utc)
    acceptance.revoke_reason = reason
    branch.status = BranchStatus.commissioning.value
    audit.log(db, user.id, "revoke_branch_acceptance", "dc_branch", branch.id,
              {"branch": branch_code, "reason": reason})
    db.flush()
    return acceptance


# ---------- 只读汇总 ----------

def project_overview(db: Session, project: models.SiteProject) -> dict:
    branches = []
    for branch in sorted(project.branches, key=lambda b: b.branch_code):
        bindings = active_bindings(db, branch)
        acceptance = active_acceptance(db, branch)
        receipts = {
            step: (latest_active_receipt(db, branch, step).result
                   if latest_active_receipt(db, branch, step) else None)
            for step in STEP_ORDER
        }
        branches.append({
            "id": branch.id,
            "branch_code": branch.branch_code,
            "status": branch.status,
            "locked": branch.locked,
            "lock_reason": branch.lock_reason,
            "min_modules": branch.min_modules,
            "inverter_input": branch.inverter_input,
            "f3_count": active_f3_count(db, branch),
            "bindings": [
                {"module_serial": b.module_serial, "module_model": b.module_model,
                 "slot_no": b.slot_no, "harness_no": b.harness_no,
                 "protector_no": b.protector_no, "state": b.state}
                for b in bindings
            ],
            "run_blockers": run_blockers(db, branch),
            "receipts": receipts,
            "commissioned_ok": branch_commissioned_ok(db, branch),
            "accepted": bool(acceptance),
            "accepted_capacity": acceptance.accepted_capacity if acceptance else 0,
        })
    return {
        "project_no": project.project_no,
        "name": project.name,
        "grounding_status": project.grounding_status,
        "grounding_passed": grounding_passed(project),
        "branches": branches,
        "deliverable_f3_now": sum(
            active_f3_count(db, b)
            for b in project.branches
            if not b.locked and not run_blockers(db, b)
        ),
    }
