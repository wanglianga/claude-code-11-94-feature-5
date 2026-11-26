from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(32))
    team: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Batch(Base):
    """到货批次，如样例 L-7"""

    __tablename__ = "batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    oem: Mapped[str] = mapped_column(String(128))
    source_vehicle: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default="open")  # open|frozen|closed
    freeze_strategy: Mapped[str | None] = mapped_column(String(16), nullable=True)  # batch|single
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    packs: Mapped[list["Pack"]] = relationship(back_populates="batch")


class Pack(Base):
    """电池包：每包唯一序列号"""

    __tablename__ = "packs"

    id: Mapped[int] = mapped_column(primary_key=True)
    serial_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    oem: Mapped[str] = mapped_column(String(128))
    source_vehicle: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), default="received", index=True)
    quarantine_slot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    responsible_team: Mapped[str | None] = mapped_column(String(64), nullable=True)
    frozen: Mapped[bool] = mapped_column(Boolean, default=False)  # 单包冻结标记
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    batch: Mapped["Batch"] = relationship(back_populates="packs")
    transport_events: Mapped[list["TransportEvent"]] = relationship(
        back_populates="pack", cascade="all, delete-orphan"
    )
    modules: Mapped[list["Module"]] = relationship(back_populates="pack")


class TransportEvent(Base):
    """运输中的碰撞 / 浸水 / 热事件记录（不可被 BMS 正常读数抵消）"""

    __tablename__ = "transport_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("packs.id"))
    event_type: Mapped[str] = mapped_column(String(16))  # collision|water|thermal
    description: Mapped[str] = mapped_column(Text, default="")
    source_doc: Mapped[str] = mapped_column(String(128), default="")  # 回执编号
    case_closed: Mapped[bool] = mapped_column(Boolean, default=False)  # 热事件结案标记
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    pack: Mapped["Pack"] = relationship(back_populates="transport_events")


class Receipt(Base):
    """收货单：重复扫码只返回原单"""

    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("packs.id"), unique=True)
    receiver_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    scan_payload: Mapped[str] = mapped_column(Text)
    quarantine_slot: Mapped[str | None] = mapped_column(String(64), nullable=True)
    responsible_team: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class QuarantineRecord(Base):
    """隔离记录：区分整批隔离与单包隔离"""

    __tablename__ = "quarantine_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    pack_id: Mapped[int | None] = mapped_column(ForeignKey("packs.id"), nullable=True)
    scope: Mapped[str] = mapped_column(String(16))  # batch|single
    reason: Mapped[str] = mapped_column(Text)
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    released: Mapped[bool] = mapped_column(Boolean, default=False)
    release_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WorkOrder(Base):
    """拆解工单"""

    __tablename__ = "work_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("packs.id"))
    status: Mapped[str] = mapped_column(String(32), default="created")
    # created|in_progress|pending_verification|completed
    witness1_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    witness2_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    witnessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Module(Base):
    """模组：父子关系指向来源包；无法确认父子关系时隔离待核"""

    __tablename__ = "modules"
    __table_args__ = (UniqueConstraint("serial_no", name="uq_module_serial"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    serial_no: Mapped[str] = mapped_column(String(64), index=True)
    pack_id: Mapped[int | None] = mapped_column(ForeignKey("packs.id"), nullable=True)
    work_order_id: Mapped[int | None] = mapped_column(ForeignKey("work_orders.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="linked")
    # linked|quarantine_review|reusable|pending_recycle|outbound|rejected_returned
    unknown_parent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    pack: Mapped["Pack | None"] = relationship(back_populates="modules")


class LabelHistory(Base):
    """重贴标签：保留旧号、操作者与时间，换标需两人分别确认"""

    __tablename__ = "label_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(16))  # pack|module
    entity_id: Mapped[int] = mapped_column(Integer)
    old_serial: Mapped[str] = mapped_column(String(64))
    new_serial: Mapped[str] = mapped_column(String(64))
    operator1_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    operator2_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Device(Base):
    """检测设备：含校准有效期"""

    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_no: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    calibrated_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InspectionRecord(Base):
    """检测台回执：绝缘测试、BMS 读数、复检结论"""

    __tablename__ = "inspection_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("packs.id"))
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    is_reinspection: Mapped[bool] = mapped_column(Boolean, default=False)
    insulation_pass: Mapped[bool] = mapped_column(Boolean)
    bms_reading_ok: Mapped[bool] = mapped_column(Boolean)
    result: Mapped[str] = mapped_column(String(16))  # pass|fail|pending
    inspector_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Approval(Base):
    """安全放行单（带版本；退回补检后旧单 voided，拣货单与买家通知同步更正）"""

    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("packs.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    decision: Mapped[str] = mapped_column(String(16))  # echelon|recycle|reinspect
    status: Mapped[str] = mapped_column(String(16), default="active")  # active|voided|superseded
    purpose: Mapped[str | None] = mapped_column(String(128), nullable=True)       # 用途
    consignee: Mapped[str | None] = mapped_column(String(128), nullable=True)     # 收货人
    quantity_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)    # 限数量
    approver_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    rationale: Mapped[str] = mapped_column(Text, default="")
    voided_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PickingOrder(Base):
    """仓库拣货单：只能按已批准去向拣货"""

    __tablename__ = "picking_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    approval_id: Mapped[int] = mapped_column(ForeignKey("approvals.id"))
    pack_id: Mapped[int] = mapped_column(ForeignKey("packs.id"))
    status: Mapped[str] = mapped_column(String(16), default="waiting")
    # waiting|corrected|picked|cancelled
    warehouse_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    correction_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    picked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OutboundOrder(Base):
    """出库单：限数量、用途、收货人；装车后不可删除，只能召回/退运"""

    __tablename__ = "outbound_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    approval_id: Mapped[int] = mapped_column(ForeignKey("approvals.id"))
    pack_id: Mapped[int] = mapped_column(ForeignKey("packs.id"))
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(128))
    consignee: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), default="created")
    # created|notified|shipped|rejected|recalled|returned|signed
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BuyerNotification(Base):
    """下游买家通知；放行单失效时发送更正通知"""

    __tablename__ = "buyer_notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    outbound_order_id: Mapped[int] = mapped_column(ForeignKey("outbound_orders.id"))
    consignee: Mapped[str] = mapped_column(String(128))
    message: Mapped[str] = mapped_column(Text)
    corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SignOff(Base):
    """下游签收端：签收或拒收（拒收只能退回隔离待复核）"""

    __tablename__ = "sign_offs"

    id: Mapped[int] = mapped_column(primary_key=True)
    outbound_order_id: Mapped[int] = mapped_column(ForeignKey("outbound_orders.id"))
    action: Mapped[str] = mapped_column(String(16))  # signed|rejected
    signer: Mapped[str] = mapped_column(String(128))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RecycleWeighing(Base):
    """回收称重记录"""

    __tablename__ = "recycle_weighings"

    id: Mapped[int] = mapped_column(primary_key=True)
    module_id: Mapped[int | None] = mapped_column(ForeignKey("modules.id"), nullable=True)
    pack_id: Mapped[int | None] = mapped_column(ForeignKey("packs.id"), nullable=True)
    weight_kg: Mapped[float] = mapped_column(Float)
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Reconciliation(Base):
    """批次数量核对：差额未解释前阻止批次结清"""

    __tablename__ = "reconciliations"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    dismantled_qty: Mapped[int] = mapped_column(Integer, default=0)   # 实际拆出数量
    released_qty: Mapped[int] = mapped_column(Integer, default=0)      # 放行数量
    shipped_qty: Mapped[int] = mapped_column(Integer, default=0)       # 已发数量
    recycled_weight_kg: Mapped[float] = mapped_column(Float, default=0.0)
    difference: Mapped[int] = mapped_column(Integer, default=0)
    explained: Mapped[bool] = mapped_column(Boolean, default=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RecallOrder(Base):
    """召回 / 退运：装车货物不能删除，只能走召回或退运"""

    __tablename__ = "recall_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    outbound_order_id: Mapped[int] = mapped_column(ForeignKey("outbound_orders.id"))
    kind: Mapped[str] = mapped_column(String(16))  # recall|return
    reason: Mapped[str] = mapped_column(Text)
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    """全链路审计日志"""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------- 安装与调试工作台 ----------

class SiteProject(Base):
    """现场项目：接地检查为三条支路共用的前置条件。"""

    __tablename__ = "site_projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    # 共用接地状态：pending|first_failed|passed|retest_failed
    grounding_status: Mapped[str] = mapped_column(String(16), default="pending")
    grounding_passed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    branches: Mapped[list["DcBranch"]] = relationship(back_populates="project")


class DcBranch(Base):
    """可独立隔离、分别接入逆变器输入的直流支路（G1/G2/G3）。"""

    __tablename__ = "dc_branches"
    __table_args__ = (UniqueConstraint("project_id", "branch_code", name="uq_branch_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("site_projects.id"))
    branch_code: Mapped[str] = mapped_column(String(16), index=True)  # G1|G2|G3
    min_modules: Mapped[int] = mapped_column(Integer, default=2)      # 每支至少两台
    inverter_input: Mapped[str] = mapped_column(String(64), default="INV-IN")
    # planned|installing|locked|ready|commissioning|accepted
    status: Mapped[str] = mapped_column(String(16), default="planned", index=True)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)      # 隔离锁定（如 G2 等待替换件）
    lock_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    project: Mapped["SiteProject"] = relationship(back_populates="branches")
    bindings: Mapped[list["InstallBinding"]] = relationship(back_populates="branch")


class SiteModule(Base):
    """现场模组：含固件型号 F2/F3 与到场状态（替换件次日到场）。"""

    __tablename__ = "site_modules"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("site_projects.id"))
    serial_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    model: Mapped[str] = mapped_column(String(8), index=True)  # F2|F3
    on_site: Mapped[bool] = mapped_column(Boolean, default=True)  # 替换件未到场时为 False
    arrives_next_day: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class InstallBinding(Base):
    """安装扫码绑定：序列号 + 支路 + 槽位 + 线束 + 保护件；替换后旧绑定失效留痕、重新绑定实际位置。"""

    __tablename__ = "install_bindings"
    __table_args__ = (
        # 仅对生效绑定限制：同一支路槽位同时只能有一个 active（superseded 历史可多条）
        Index("uq_active_slot", "branch_id", "slot_no", unique=True,
              postgresql_where=text("state = 'active'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("dc_branches.id"))
    module_id: Mapped[int | None] = mapped_column(ForeignKey("site_modules.id"), nullable=True)
    module_serial: Mapped[str] = mapped_column(String(64))  # 冗余保存扫码序列号，便于留痕
    module_model: Mapped[str] = mapped_column(String(8))
    slot_no: Mapped[str] = mapped_column(String(32))
    harness_no: Mapped[str] = mapped_column(String(64))    # 线束
    protector_no: Mapped[str] = mapped_column(String(64))  # 保护件
    installer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    state: Mapped[str] = mapped_column(String(16), default="active")  # active|superseded
    note: Mapped[str] = mapped_column(Text, default="")
    bound_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    branch: Mapped["DcBranch"] = relationship(back_populates="bindings")


class GroundingCheck(Base):
    """共用接地检查记录：首测 / 复测历史。"""

    __tablename__ = "grounding_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("site_projects.id"))
    attempt: Mapped[str] = mapped_column(String(16))  # first|retest
    passed: Mapped[bool] = mapped_column(Boolean)
    resistance_ohm: Mapped[float] = mapped_column(Float, default=0.0)
    engineer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CommissionReceipt(Base):
    """调试回执：绝缘 / 通讯 / 低功率 / 带载 四步；带载含阶梯读数与中止原因。
    替换模组后受影响支路的回执失效（voided），须重做。"""

    __tablename__ = "commission_receipts"

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("dc_branches.id"))
    step: Mapped[str] = mapped_column(String(16))  # insulation|comm|low_power|load
    result: Mapped[str] = mapped_column(String(16))  # passed|failed|aborted
    is_rework: Mapped[bool] = mapped_column(Boolean, default=False)
    engineer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    readings: Mapped[dict] = mapped_column(JSON, default=dict)
    abort_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    voided: Mapped[bool] = mapped_column(Boolean, default=False)
    voided_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    ladder: Mapped[list["LoadLadderReading"]] = relationship(
        back_populates="receipt", cascade="all, delete-orphan"
    )


class LoadLadderReading(Base):
    """带载回执的各功率阶梯读数。"""

    __tablename__ = "load_ladder_readings"

    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey("commission_receipts.id"))
    step_no: Mapped[int] = mapped_column(Integer)
    target_power_kw: Mapped[float] = mapped_column(Float)
    measured_power_kw: Mapped[float] = mapped_column(Float)
    voltage_v: Mapped[float] = mapped_column(Float, default=0.0)
    current_a: Mapped[float] = mapped_column(Float, default=0.0)
    temp_c: Mapped[float] = mapped_column(Float, default=0.0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    receipt: Mapped["CommissionReceipt"] = relationship(back_populates="ladder")


class BranchAcceptance(Base):
    """业主按已验收支路签收；各支路独立，退回 G1 不撤销 G3 已生效验收。"""

    __tablename__ = "branch_acceptances"

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("dc_branches.id"))
    status: Mapped[str] = mapped_column(String(16), default="accepted")  # accepted|revoked
    accepted_capacity: Mapped[int] = mapped_column(Integer)  # 签收时合格 F3 数量快照
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(Text, default="")
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PowerEvent(Base):
    """停送电记录：用于统计两种安排的停送电次数。"""

    __tablename__ = "power_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("site_projects.id"))
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("dc_branches.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(16))  # power_on|power_off
    operator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SiteNotification(Base):
    """现场通知：区分全场通知与单支路通知（通知范围）。"""

    __tablename__ = "site_notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("site_projects.id"))
    scope: Mapped[str] = mapped_column(String(16))  # site_wide|branch
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("dc_branches.id"), nullable=True)
    audience: Mapped[str] = mapped_column(String(128), default="现场/业主/见证方")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
