"""两种调试安排对比（只读规划测算，不修改任何业务数据）。

安排 A（wait_single_window）：等次日 F3 替换件到场，替换 G2 的 F2 后，在一次调试窗口统一验收三支；
    减少重复停送电、见证与通知，但 G1/G3 的合格容量也要等一晚。
安排 B（isolate_g2_phased）：先隔离锁定 G2，当日分别调试并验收 G1、G3（先交付五台 F3），
    次日替换件到场后为 G2 办补充验收；较早恢复容量，但需两次现场交接，G2 在全部复测前保持锁定。

对比维度：首批可用容量、停送电次数、未验支路、通知范围。
硬性边界：接地复测未通过时两种安排都不得上电；F2 不得进入任何运行支路。
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models
from ..enums import GroundingStatus, ModuleModel, NotificationScope
from . import installation


def _branch_f3(db: Session, branch: models.DcBranch) -> int:
    return installation.active_f3_count(db, branch)


def _branch_non_f3(db: Session, branch: models.DcBranch) -> int:
    bindings = installation.active_bindings(db, branch)
    return sum(1 for b in bindings if b.module_model != ModuleModel.F3.value)


def compare_arrangements(db: Session, project: models.SiteProject) -> dict:
    branches = sorted(project.branches, key=lambda b: b.branch_code)

    # 次日到场的 F3 替换件数量（on_site=False 表示尚未到场）
    replacement_f3 = len(db.scalars(
        select(models.SiteModule).where(
            models.SiteModule.project_id == project.id,
            models.SiteModule.on_site.is_(False),
            models.SiteModule.model == ModuleModel.F3.value,
        )
    ).all())

    runnable_now: list[models.DcBranch] = []
    blocked_now: list[models.DcBranch] = []
    for branch in branches:
        if branch.locked or installation.run_blockers(db, branch):
            blocked_now.append(branch)
        else:
            runnable_now.append(branch)

    grounding_ok = installation.grounding_passed(project)
    grounding_blocked = not grounding_ok

    # 当日即可交付的 F3（安排 B 首批）：当前已满足运行门禁且未锁定的支路
    phased_first_capacity = sum(_branch_f3(db, b) for b in runnable_now)
    phased_first_branches = [b.branch_code for b in runnable_now]
    phased_unaccepted = [b.branch_code for b in blocked_now]

    # 安排 A：替换件到场、F2 全部替换后，三支路统一验收的总 F3 容量
    available_replacement = replacement_f3
    wait_total = 0
    wait_branch_detail = []
    for branch in branches:
        if branch in runnable_now:
            f3 = _branch_f3(db, branch)
        else:
            need = _branch_non_f3(db, branch)  # 需替换掉的非 F3 数量
            use = min(need, available_replacement)
            available_replacement -= use
            f3 = _branch_f3(db, branch) + use
        wait_total += f3
        wait_branch_detail.append({"branch": branch.branch_code, "f3_after_replacement": f3})

    common_rule = {
        "grounding_status": project.grounding_status,
        "grounding_passed": grounding_ok,
        "f2_never_runnable": True,
        "inverter_only_supports": ModuleModel.F3.value,
        "replacement_f3_next_day": replacement_f3,
    }

    plan_a = {
        "key": "wait_single_window",
        "title": "等替换件到场，一次调试窗口统一验收三支",
        "earliest_delivery": "次日（替换 F3 到场并完成 G2 替换、重绑与复测后）",
        "first_batch_branches": [b.branch_code for b in branches],
        "first_batch_capacity_f3": 0 if grounding_blocked else wait_total,
        "qualified_capacity_held_overnight_f3": 0 if grounding_blocked else phased_first_capacity,
        "unaccepted_branches_at_first_batch": [] if not grounding_blocked else [b.branch_code for b in branches],
        "power_on_count": 0 if grounding_blocked else 1,
        "power_off_count": 0 if grounding_blocked else 1,
        "power_cycles": 0 if grounding_blocked else 1,
        "notification_scope": NotificationScope.site_wide.value,
        "notification_count": 0 if grounding_blocked else 1,
        "notification_coverage": [b.branch_code for b in branches],
        "site_handovers": 0 if grounding_blocked else 1,
        "branch_detail": wait_branch_detail,
        "energization_allowed": grounding_ok,
        "blocked_reason": _grounding_reason(project) if grounding_blocked else None,
    }

    plan_b = {
        "key": "isolate_g2_phased",
        "title": "隔离 G2，先调试验收 G1/G3，次日为 G2 补充验收",
        "earliest_delivery": "当日（G1/G3 先恢复容量）",
        "first_batch_branches": phased_first_branches,
        "first_batch_capacity_f3": 0 if grounding_blocked else phased_first_capacity,
        "qualified_capacity_held_overnight_f3": 0,
        "unaccepted_branches_at_first_batch": phased_unaccepted,
        "power_on_count": 0 if grounding_blocked else 2,
        "power_off_count": 0 if grounding_blocked else 2,
        "power_cycles": 0 if grounding_blocked else 2,
        "notification_scope": NotificationScope.branch.value,
        "notification_count": 0 if grounding_blocked else 2,
        "notification_coverage": phased_first_branches + phased_unaccepted,
        "site_handovers": 0 if grounding_blocked else 2,
        "locked_branches": [b.branch_code for b in branches if b.locked],
        "second_day_supplement_branches": phased_unaccepted,
        "energization_allowed": grounding_ok,
        "blocked_reason": _grounding_reason(project) if grounding_blocked else None,
    }

    return {
        "project_no": project.project_no,
        "rules": common_rule,
        "arrangements": [plan_a, plan_b],
        "comparison_table": [
            {"metric": "首批可用 F3 容量（台）",
             "wait_single_window": plan_a["first_batch_capacity_f3"],
             "isolate_g2_phased": plan_b["first_batch_capacity_f3"]},
            {"metric": "首批交付时点",
             "wait_single_window": plan_a["earliest_delivery"],
             "isolate_g2_phased": plan_b["earliest_delivery"]},
            {"metric": "G1/G3 合格容量滞留过夜（台）",
             "wait_single_window": plan_a["qualified_capacity_held_overnight_f3"],
             "isolate_g2_phased": plan_b["qualified_capacity_held_overnight_f3"]},
            {"metric": "停送电循环（次）",
             "wait_single_window": plan_a["power_cycles"],
             "isolate_g2_phased": plan_b["power_cycles"]},
            {"metric": "首批未验支路",
             "wait_single_window": "无（三支一并验收）" if not grounding_blocked else "全部不得上电",
             "isolate_g2_phased": "、".join(phased_unaccepted) if phased_unaccepted and not grounding_blocked else ("无" if not grounding_blocked else "全部不得上电")},
            {"metric": "通知范围",
             "wait_single_window": f"全场一次（覆盖 {'、'.join(plan_a['notification_coverage'])}）",
             "isolate_g2_phased": f"分两批支路通知（首批 {'、'.join(phased_first_branches) or '无'}；补充 {'、'.join(phased_unaccepted) or '无'}）"},
            {"metric": "现场交接/见证（次）",
             "wait_single_window": plan_a["site_handovers"],
             "isolate_g2_phased": plan_b["site_handovers"]},
        ],
        "conclusion": _conclusion(grounding_blocked, wait_total, phased_first_capacity,
                                  phased_first_branches, phased_unaccepted),
    }


def _grounding_reason(project: models.SiteProject) -> str:
    if project.grounding_status == GroundingStatus.first_failed.value:
        return "共用接地首测失败且复测尚未通过，全场均不得上电"
    if project.grounding_status == GroundingStatus.retest_failed.value:
        return "共用接地复测未通过，两种安排都不得上电"
    return "共用接地尚未检查合格，全场均不得上电"


def _conclusion(grounding_blocked: bool, wait_total: int, phased_capacity: int,
                phased_branches: list[str], blocked_branches: list[str]) -> dict:
    if grounding_blocked:
        return {
            "wait_single_window": "接地未合格：不得上电，两种安排首批容量均为 0，须先完成接地复测。",
            "isolate_g2_phased": "接地未合格：即使隔离 G2 也不得对 G1/G3 上电，先恢复共用接地前置。",
            "recommendation": "任安排都必须等接地复测通过；F2 在任何情况下都不得进入运行支路。",
        }
    return {
        "wait_single_window": (
            f"一次窗口统一验收三支，首批可得 {wait_total} 台 F3，停送电仅 1 次、全场通知 1 次、交接 1 次；"
            "代价是 G1/G3 的合格容量也要等替换件到场后的次日才能交付。"
        ),
        "isolate_g2_phased": (
            f"当日先交付 {'、'.join(phased_branches)} 共 {phased_capacity} 台 F3，较早恢复容量；"
            f"但 {'、'.join(blocked_branches)} 首批未验且须保持锁定，次日补充验收，停送电 2 次、分批通知、两次现场交接。"
        ),
        "recommendation": (
            "业主以尽早取得可用容量为优先 → 选隔离 G2 分批验收（当日 5 台 F3）；"
            "若更看重减少停送电/见证/通知与一次交接 → 选等替换件单窗口（次日 7 台 F3 一次交付）。"
        ),
    }
