"""初始化种子数据：角色账号、检测设备、样例批次 L-7（P-1~P-4）、安装调试现场 SITE-01（G1/G2/G3）。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .enums import (
    BindingState,
    BranchStatus,
    PackStatus,
)
from .services import receiving, safety
from .services.errors import BusinessRuleError

SEED_USERS = [
    ("u_receiver", "王接收", "receiver", "收货一班"),
    ("u_dismantler", "李拆解", "dismantler", "拆解一班"),
    ("u_dismantler2", "赵拆解", "dismantler", "拆解二班"),
    ("u_safety", "陈安全", "safety", "安全工程组"),
    ("u_warehouse", "孙仓储", "warehouse", "仓储班"),
    ("u_downstream", "周买家", "downstream", "华东储能公司"),
    ("u_admin", "管理员", "admin", "中心管理组"),
    ("u_installer", "郑安装", "installer", "现场安装队"),
    ("u_engineer", "冯调试", "engineer", "调试工程组"),
    ("u_owner", "蒋业主", "owner", "业主代表组"),
]

# SITE-01 现场接线：G1 两台 F3；G2 一台 F2 + 一台 F3（F2 待次日 F3 替换）；G3 三台 F3。
SITE_NO = "SITE-01"
SITE_BRANCHES = {
    "G1": [("F3-G1-01", "F3", True), ("F3-G1-02", "F3", True)],
    "G2": [("F2-G2-01", "F2", True), ("F3-G2-02", "F3", True)],
    "G3": [("F3-G3-01", "F3", True), ("F3-G3-02", "F3", True), ("F3-G3-03", "F3", True)],
}
# 替换 G2 中 F2 的 F3 模组，次日到场
REPLACEMENT_MODULE = ("F3-RPL-01", "F3")


def seed(db: Session) -> dict:
    created = {"users": 0, "devices": 0, "batch": None, "packs": []}
    user_map: dict[str, models.User] = {}
    for username, display_name, role, team in SEED_USERS:
        u = db.scalar(select(models.User).where(models.User.username == username))
        if not u:
            u = models.User(username=username, display_name=display_name, role=role, team=team)
            db.add(u)
            created["users"] += 1
        user_map[username] = u
    db.flush()

    now = datetime.now(timezone.utc)
    dev_ok = db.scalar(select(models.Device).where(models.Device.device_no == "DEV-OK"))
    if not dev_ok:
        dev_ok = models.Device(device_no="DEV-OK", name="绝缘/BMS 综合检测台 A",
                               calibrated_until=now + timedelta(days=365))
        db.add(dev_ok)
        created["devices"] += 1
    dev_exp = db.scalar(select(models.Device).where(models.Device.device_no == "DEV-EXPIRED"))
    if not dev_exp:
        dev_exp = models.Device(device_no="DEV-EXPIRED", name="旧检测台 B（校准过期）",
                                calibrated_until=now - timedelta(days=30))
        db.add(dev_exp)
        created["devices"] += 1
    db.flush()

    if not db.scalar(select(models.Batch).where(models.Batch.batch_no == "L-7")):
        created["batch"] = _seed_l7(db, user_map, dev_ok)
    else:
        created["batch"] = "L-7 已存在，跳过"

    if not db.scalar(select(models.SiteProject).where(models.SiteProject.project_no == SITE_NO)):
        created["site"] = _seed_site(db, user_map)
    else:
        created["site"] = f"{SITE_NO} 已存在，跳过"

    db.commit()
    return created


def _seed_l7(db: Session, user_map: dict[str, models.User], dev_ok: models.Device) -> str:
    receiver = user_map["u_receiver"]
    common = dict(batch_no="L-7", oem="远景车企", source_vehicle="车辆 VIN-L7-2026",
                  scan_payload="scanner-v1")
    # P-1：碰撞记录且未复检
    receiving.receive_pack(
        db, user=receiver, serial_no="P-1",
        quarantine_slot="Q-A-01", responsible_team="收货一班",
        events=[{"event_type": "collision", "description": "运输途中右侧碰撞",
                 "source_doc": "COL-2026-001", "case_closed": False}],
        **common,
    )
    # P-2~P-4：身份链完整、无共同热事件
    for idx, slot in enumerate(("Q-A-02", "Q-A-03", "Q-A-04"), start=2):
        receiving.receive_pack(
            db, user=receiver, serial_no=f"P-{idx}",
            quarantine_slot=slot, responsible_team="收货一班", events=[], **common,
        )
    db.flush()

    # P-2~P-4 检测合格（合格设备、绝缘通过、BMS 正常）
    for serial in ("P-2", "P-3", "P-4"):
        pack = db.scalar(select(models.Pack).where(models.Pack.serial_no == serial))
        rec = models.InspectionRecord(
            pack_id=pack.id, device_id=dev_ok.id, is_reinspection=False,
            insulation_pass=True, bms_reading_ok=True, result="pass",
            inspector_id=user_map["u_safety"].id, note="出厂初检合格",
        )
        db.add(rec)
        pack.status = PackStatus.pending_approval.value
    db.flush()
    return "L-7"


def _seed_site(db: Session, user_map: dict[str, models.User]) -> str:
    """播种 SITE-01：G1/G2/G3 接线、F2 待替换、F3 替换件次日到场；不预设接地结论与调试结果。"""
    installer = user_map["u_installer"]
    project = models.SiteProject(
        project_no=SITE_NO, name="储能电站直流侧安装调试项目",
        note="三条独立直流支路，接地检查共用；G2 含一台 F2 待次日 F3 替换。",
    )
    db.add(project)
    db.flush()

    for branch_code, modules in SITE_BRANCHES.items():
        branch = models.DcBranch(
            project_id=project.id, branch_code=branch_code, min_modules=2,
            inverter_input=f"INV-{branch_code}",
            status=BranchStatus.installing.value,
        )
        db.add(branch)
        db.flush()
        for idx, (serial, model, on_site) in enumerate(modules, start=1):
            site_module = models.SiteModule(
                project_id=project.id, serial_no=serial, model=model, on_site=on_site)
            db.add(site_module)
            db.flush()
            db.add(models.InstallBinding(
                branch_id=branch.id, module_id=site_module.id, module_serial=serial,
                module_model=model, slot_no=f"{branch_code}-S{idx}",
                harness_no=f"H-{branch_code}-{idx}", protector_no=f"PR-{branch_code}-{idx}",
                installer_id=installer.id, state=BindingState.active.value,
            ))
        db.flush()

    # 替换 G2 中 F2 的 F3 模组：次日到场（on_site=False）
    rpl_serial, rpl_model = REPLACEMENT_MODULE
    db.add(models.SiteModule(
        project_id=project.id, serial_no=rpl_serial, model=rpl_model,
        on_site=False, arrives_next_day=True, note="替换 G2 中 F2 的 F3，次日到场"))
    db.flush()
    return SITE_NO
