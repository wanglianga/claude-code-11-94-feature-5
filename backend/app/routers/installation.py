"""安装与调试工作台路由。

角色边界：
- installer 安装队：扫码登记模组、绑定序列号/支路/槽位/线束/保护件、收尾安装、替换重绑；
- engineer 调试工程师：接地检查、隔离锁定、停送电、四步调试回执；
- owner 业主：按已验收支路签收 / 撤销本支路验收；
- admin 中心管理员：具备上述全部能力并可创建项目/支路。
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..deps import get_current_user, require_roles
from ..schemas import (
    AcceptanceIn,
    BindingIn,
    BranchIn,
    BranchLockIn,
    BranchRefIn,
    GroundingIn,
    ModuleArrivedIn,
    NotifyIn,
    PowerEventIn,
    ProjectIn,
    ReceiptIn,
    ReplaceModuleIn,
    RevokeAcceptanceIn,
    SiteModuleIn,
)
from ..serializers import (
    acceptance_out,
    binding_out,
    branch_full_out,
    commission_receipt_out,
    grounding_out,
    project_out,
    site_module_out,
    site_notification_out,
    power_event_out,
)
from ..services import arrangement, installation
from ..services.errors import BusinessRuleError

router = APIRouter(prefix="/api/installation", tags=["installation"])

INSTALL_ROLES = ("installer", "engineer", "admin")
ENGINEER_ROLES = ("engineer", "admin")
OWNER_ROLES = ("owner", "admin")


# ---------- 项目 / 支路 ----------

@router.post("/projects")
def create_project(body: ProjectIn, db: Session = Depends(get_db),
                   _: models.User = Depends(require_roles(*ENGINEER_ROLES))):
    existing = db.scalar(select(models.SiteProject).where(models.SiteProject.project_no == body.project_no))
    if existing:
        raise BusinessRuleError(f"项目 {body.project_no} 已存在")
    project = models.SiteProject(project_no=body.project_no, name=body.name, note=body.note)
    db.add(project)
    db.flush()
    db.commit()
    return {"ok": True, "project": project_out(db, project)}


@router.get("/projects")
def list_projects(db: Session = Depends(get_db), _: models.User = Depends(get_current_user)):
    rows = db.scalars(select(models.SiteProject).order_by(models.SiteProject.id)).all()
    return [project_out(db, p) for p in rows]


@router.get("/projects/{project_no}/overview")
def project_overview(project_no: str, db: Session = Depends(get_db),
                     _: models.User = Depends(get_current_user)):
    project = installation._get_project(db, project_no)
    return installation.project_overview(db, project)


@router.post("/branches")
def create_branch(body: BranchIn, db: Session = Depends(get_db),
                  _: models.User = Depends(require_roles(*ENGINEER_ROLES))):
    project = installation._get_project(db, body.project_no)
    dup = db.scalar(select(models.DcBranch).where(
        models.DcBranch.project_id == project.id,
        models.DcBranch.branch_code == body.branch_code))
    if dup:
        raise BusinessRuleError(f"支路 {body.branch_code} 已存在")
    branch = models.DcBranch(
        project_id=project.id, branch_code=body.branch_code,
        min_modules=body.min_modules, inverter_input=body.inverter_input)
    db.add(branch)
    db.commit()
    db.refresh(branch)
    return {"ok": True, "branch": branch_full_out(db, branch)}


# ---------- 模组登记 / 到场 ----------

@router.post("/modules")
def register_module(body: SiteModuleIn, db: Session = Depends(get_db),
                    _: models.User = Depends(require_roles(*INSTALL_ROLES))):
    module = installation.register_module(
        db, user=_, project_no=body.project_no, serial_no=body.serial_no,
        model=body.model, on_site=body.on_site,
        arrives_next_day=body.arrives_next_day, note=body.note)
    db.commit()
    return {"ok": True, "module": site_module_out(module)}


@router.get("/modules")
def list_modules(project_no: str | None = None, db: Session = Depends(get_db),
                 _: models.User = Depends(get_current_user)):
    stmt = select(models.SiteModule).order_by(models.SiteModule.id)
    if project_no:
        project = installation._get_project(db, project_no)
        stmt = stmt.where(models.SiteModule.project_id == project.id)
    return [site_module_out(m) for m in db.scalars(stmt).all()]


@router.post("/modules/arrived")
def module_arrived(body: ModuleArrivedIn, db: Session = Depends(get_db),
                   _: models.User = Depends(require_roles(*INSTALL_ROLES))):
    module = installation.mark_module_arrived(db, user=_, serial_no=body.serial_no)
    db.commit()
    return {"ok": True, "module": site_module_out(module)}


# ---------- 安装扫码绑定 ----------

@router.post("/bindings")
def scan_binding(body: BindingIn, db: Session = Depends(get_db),
                 user: models.User = Depends(require_roles(*INSTALL_ROLES))):
    binding = installation.scan_binding(
        db, user=user, project_no=body.project_no, branch_code=body.branch_code,
        module_serial=body.module_serial, slot_no=body.slot_no,
        harness_no=body.harness_no, protector_no=body.protector_no, note=body.note)
    db.commit()
    return {"ok": True, "binding": binding_out(binding)}


@router.get("/bindings")
def list_bindings(project_no: str, db: Session = Depends(get_db),
                  _: models.User = Depends(get_current_user)):
    project = installation._get_project(db, project_no)
    rows = []
    for branch in sorted(project.branches, key=lambda b: b.branch_code):
        for b in db.scalars(select(models.InstallBinding)
                            .where(models.InstallBinding.branch_id == branch.id)
                            .order_by(models.InstallBinding.id)).all():
            rows.append({"branch_code": branch.branch_code, **binding_out(b)})
    return rows


@router.post("/complete-installation")
def complete_installation(body: BranchRefIn, db: Session = Depends(get_db),
                          user: models.User = Depends(require_roles(*INSTALL_ROLES))):
    branch = installation.complete_installation(
        db, user=user, project_no=body.project_no, branch_code=body.branch_code)
    db.commit()
    return {"ok": True, "branch": branch_full_out(db, branch)}


@router.post("/lock")
def set_lock(body: BranchLockIn, db: Session = Depends(get_db),
             user: models.User = Depends(require_roles(*ENGINEER_ROLES))):
    branch = installation.set_branch_lock(
        db, user=user, project_no=body.project_no, branch_code=body.branch_code,
        locked=body.locked, reason=body.reason)
    db.commit()
    return {"ok": True, "branch": branch_full_out(db, branch)}


@router.post("/replace")
def replace_module(body: ReplaceModuleIn, db: Session = Depends(get_db),
                   user: models.User = Depends(require_roles(*INSTALL_ROLES))):
    """替换模组：旧绑定失效留痕、重新绑定实际位置、受影响测试回执 voided、本支路验收撤销。"""
    binding = installation.replace_module(
        db, user=user, project_no=body.project_no, branch_code=body.branch_code,
        old_serial=body.old_serial, new_serial=body.new_serial,
        slot_no=body.slot_no, harness_no=body.harness_no, protector_no=body.protector_no)
    db.commit()
    return {"ok": True, "binding": binding_out(binding)}


# ---------- 共用接地 ----------

@router.post("/grounding")
def submit_grounding(body: GroundingIn, db: Session = Depends(get_db),
                     user: models.User = Depends(require_roles(*ENGINEER_ROLES))):
    check = installation.submit_grounding(
        db, user=user, project_no=body.project_no, attempt=body.attempt,
        passed=body.passed, resistance_ohm=body.resistance_ohm, note=body.note)
    db.commit()
    return {"ok": True, "grounding": grounding_out(check)}


@router.get("/grounding/{project_no}")
def list_grounding(project_no: str, db: Session = Depends(get_db),
                   _: models.User = Depends(get_current_user)):
    project = installation._get_project(db, project_no)
    rows = db.scalars(select(models.GroundingCheck)
                      .where(models.GroundingCheck.project_id == project.id)
                      .order_by(models.GroundingCheck.id)).all()
    return {"project_no": project_no, "grounding_status": project.grounding_status,
            "grounding_passed": installation.grounding_passed(project),
            "checks": [grounding_out(g) for g in rows]}


# ---------- 停送电 ----------

@router.post("/power")
def power_event(body: PowerEventIn, db: Session = Depends(get_db),
                user: models.User = Depends(require_roles(*ENGINEER_ROLES))):
    event = installation.record_power_event(
        db, user=user, project_no=body.project_no, branch_code=body.branch_code,
        kind=body.kind, reason=body.reason)
    db.commit()
    return {"ok": True, "power_event": power_event_out(event)}


@router.get("/power-events/{project_no}")
def list_power_events(project_no: str, db: Session = Depends(get_db),
                      _: models.User = Depends(get_current_user)):
    project = installation._get_project(db, project_no)
    rows = db.scalars(select(models.PowerEvent)
                      .where(models.PowerEvent.project_id == project.id)
                      .order_by(models.PowerEvent.id)).all()
    return [power_event_out(e) for e in rows]


# ---------- 四步调试回执 ----------

@router.post("/receipts")
def submit_receipt(body: ReceiptIn, db: Session = Depends(get_db),
                   user: models.User = Depends(require_roles(*ENGINEER_ROLES))):
    receipt = installation.submit_receipt(
        db, user=user, project_no=body.project_no, branch_code=body.branch_code,
        step=body.step, result=body.result, readings=body.readings,
        abort_reason=body.abort_reason,
        ladder=[x.model_dump() for x in body.ladder], is_rework=body.is_rework)
    db.commit()
    return {"ok": True, "receipt": commission_receipt_out(receipt)}


@router.get("/receipts/{project_no}")
def list_receipts(project_no: str, db: Session = Depends(get_db),
                  _: models.User = Depends(get_current_user)):
    project = installation._get_project(db, project_no)
    branch_ids = [b.id for b in project.branches]
    rows = db.scalars(select(models.CommissionReceipt)
                      .where(models.CommissionReceipt.branch_id.in_(branch_ids))
                      .order_by(models.CommissionReceipt.id)).all()
    return [commission_receipt_out(r) for r in rows]


# ---------- 业主按支路验收 ----------

@router.post("/acceptances")
def owner_accept(body: AcceptanceIn, db: Session = Depends(get_db),
                 user: models.User = Depends(require_roles(*OWNER_ROLES))):
    acceptance = installation.owner_accept(
        db, user=user, project_no=body.project_no, branch_code=body.branch_code, note=body.note)
    db.commit()
    return {"ok": True, "acceptance": acceptance_out(acceptance)}


@router.post("/acceptances/revoke")
def revoke_acceptance(body: RevokeAcceptanceIn, db: Session = Depends(get_db),
                      user: models.User = Depends(require_roles(*OWNER_ROLES))):
    acceptance = installation.revoke_acceptance(
        db, user=user, project_no=body.project_no, branch_code=body.branch_code,
        reason=body.reason)
    db.commit()
    return {"ok": True, "acceptance": acceptance_out(acceptance)}


@router.get("/acceptances/{project_no}")
def list_acceptances(project_no: str, db: Session = Depends(get_db),
                     _: models.User = Depends(get_current_user)):
    project = installation._get_project(db, project_no)
    branch_ids = [b.id for b in project.branches]
    rows = db.scalars(select(models.BranchAcceptance)
                      .where(models.BranchAcceptance.branch_id.in_(branch_ids))
                      .order_by(models.BranchAcceptance.id)).all()
    out = []
    for a in rows:
        branch = db.get(models.DcBranch, a.branch_id)
        out.append({"branch_code": branch.branch_code, **acceptance_out(a)})
    return out


# ---------- 现场通知 ----------

@router.post("/notifications")
def notify(body: NotifyIn, db: Session = Depends(get_db),
           _: models.User = Depends(require_roles("owner", "engineer", "admin"))):
    project = installation._get_project(db, body.project_no)
    branch = installation._get_branch(db, project, body.branch_code) if body.branch_code else None
    note = installation.notify(
        db, project, scope=body.scope, branch=branch,
        audience=body.audience, message=body.message)
    db.commit()
    return {"ok": True, "notification": site_notification_out(note)}


@router.get("/notifications/{project_no}")
def list_notifications(project_no: str, db: Session = Depends(get_db),
                       _: models.User = Depends(get_current_user)):
    project = installation._get_project(db, project_no)
    rows = db.scalars(select(models.SiteNotification)
                      .where(models.SiteNotification.project_id == project.id)
                      .order_by(models.SiteNotification.id)).all()
    return [site_notification_out(n) for n in rows]


# ---------- 两种安排对比（只读测算） ----------

@router.get("/arrangements/{project_no}/compare")
def compare_arrangements(project_no: str, db: Session = Depends(get_db),
                         _: models.User = Depends(get_current_user)):
    project = installation._get_project(db, project_no)
    return arrangement.compare_arrangements(db, project)
