"""Pydantic 请求/响应模型"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


# ---------- auth ----------
class LoginIn(BaseModel):
    username: str


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    role: str
    team: str | None = None


# ---------- receiving ----------
class TransportEventIn(BaseModel):
    event_type: str = Field(description="collision|water|thermal")
    description: str = ""
    source_doc: str = ""
    case_closed: bool = False


class ReceiveIn(BaseModel):
    batch_no: str
    serial_no: str
    oem: str
    source_vehicle: str
    scan_payload: str = "sim-scanner"
    quarantine_slot: str | None = None
    responsible_team: str | None = None
    events: list[TransportEventIn] = []
    notes: str = ""


class FreezeBatchIn(BaseModel):
    batch_no: str
    reason: str


class QuarantinePackIn(BaseModel):
    serial_no: str
    reason: str


class ReleaseQuarantineIn(BaseModel):
    serial_no: str
    note: str = ""


class UnfreezeBatchIn(BaseModel):
    batch_no: str
    note: str = ""


# ---------- dismantling ----------
class WorkOrderIn(BaseModel):
    serial_no: str
    note: str = ""


class LinkModuleIn(BaseModel):
    work_order_id: int
    module_serial: str
    witness1: str
    witness2: str


class UnknownModuleIn(BaseModel):
    work_order_id: int
    module_serial: str
    reason: str


class ResolveUnknownIn(BaseModel):
    module_serial: str
    parent_serial: str


class RelabelIn(BaseModel):
    entity_type: str = Field(description="pack|module")
    old_serial: str
    new_serial: str
    operator2: str | None = None
    confirm: bool = False


# ---------- inspection ----------
class DeviceIn(BaseModel):
    device_no: str
    name: str
    calibrated_until: datetime


class InspectionIn(BaseModel):
    serial_no: str
    device_no: str
    insulation_pass: bool
    bms_reading_ok: bool
    is_reinspection: bool = False
    note: str = ""


class ThermalCloseIn(BaseModel):
    event_id: int
    closed: bool = True


# ---------- safety ----------
class ApprovalIn(BaseModel):
    serial_no: str
    decision: str = Field(description="echelon|recycle|reinspect")
    purpose: str | None = None
    consignee: str | None = None
    quantity_limit: int | None = None
    rationale: str = ""


# ---------- warehouse ----------
class PickIn(BaseModel):
    picking_id: int


class ShipIn(BaseModel):
    outbound_id: int


class SignOffIn(BaseModel):
    outbound_id: int
    action: str = Field(description="signed|rejected")
    signer: str
    note: str = ""


class RecallIn(BaseModel):
    outbound_id: int
    kind: str = Field(description="recall|return")
    reason: str


class WeighIn(BaseModel):
    serial_no: str
    weight_kg: float


class CloseBatchIn(BaseModel):
    batch_no: str
    explanation: str | None = None


# ---------- 安装与调试工作台 ----------
class ProjectIn(BaseModel):
    project_no: str
    name: str
    note: str = ""


class BranchIn(BaseModel):
    project_no: str
    branch_code: str
    min_modules: int = 2
    inverter_input: str = "INV-IN"


class SiteModuleIn(BaseModel):
    project_no: str
    serial_no: str
    model: str = Field(description="F2|F3")
    on_site: bool = True
    arrives_next_day: bool = False
    note: str = ""


class ModuleArrivedIn(BaseModel):
    serial_no: str


class BindingIn(BaseModel):
    project_no: str
    branch_code: str
    module_serial: str
    slot_no: str
    harness_no: str
    protector_no: str
    note: str = ""


class BranchRefIn(BaseModel):
    project_no: str
    branch_code: str


class BranchLockIn(BaseModel):
    project_no: str
    branch_code: str
    locked: bool
    reason: str = ""


class ReplaceModuleIn(BaseModel):
    project_no: str
    branch_code: str
    old_serial: str
    new_serial: str
    slot_no: str
    harness_no: str
    protector_no: str


class GroundingIn(BaseModel):
    project_no: str
    attempt: str = Field(description="first|retest")
    passed: bool
    resistance_ohm: float = 0.0
    note: str = ""


class PowerEventIn(BaseModel):
    project_no: str
    branch_code: str
    kind: str = Field(description="power_on|power_off")
    reason: str = ""


class LadderReadingIn(BaseModel):
    step_no: int
    target_power_kw: float
    measured_power_kw: float
    voltage_v: float = 0.0
    current_a: float = 0.0
    temp_c: float = 0.0
    ok: bool = True


class ReceiptIn(BaseModel):
    project_no: str
    branch_code: str
    step: str = Field(description="insulation|comm|low_power|load")
    result: str = Field(description="passed|failed|aborted")
    readings: dict = {}
    abort_reason: str | None = None
    ladder: list[LadderReadingIn] = []
    is_rework: bool = False


class AcceptanceIn(BaseModel):
    project_no: str
    branch_code: str
    note: str = ""


class RevokeAcceptanceIn(BaseModel):
    project_no: str
    branch_code: str
    reason: str


class NotifyIn(BaseModel):
    project_no: str
    scope: str = Field(description="site_wide|branch")
    branch_code: str | None = None
    audience: str = "现场/业主/见证方"
    message: str
