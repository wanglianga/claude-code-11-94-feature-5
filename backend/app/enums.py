import enum


class Role(str, enum.Enum):
    receiver = "receiver"          # 接收员
    dismantler = "dismantler"      # 拆解员
    safety = "safety"              # 安全工程师
    warehouse = "warehouse"        # 仓库
    downstream = "downstream"      # 下游买家（签收端）
    admin = "admin"                # 中心管理员（整批隔离等）
    installer = "installer"        # 安装队（扫码绑定序列号/支路/槽位/线束/保护件）
    engineer = "engineer"          # 调试工程师（接地与四步回执签认）
    owner = "owner"                # 业主（按已验收支路签收）


class PackStatus(str, enum.Enum):
    received = "received"            # 接收
    quarantined = "quarantined"      # 隔离
    dismantling = "dismantling"      # 拆解
    pending_inspection = "pending_inspection"  # 待检
    pending_approval = "pending_approval"      # 待审批
    reusable = "reusable"            # 可复用（梯次利用批准）
    pending_recycle = "pending_recycle"        # 待回收
    outbound = "outbound"            # 已出库


class BatchStatus(str, enum.Enum):
    open_batch = "open"
    frozen = "frozen"                # 整批隔离
    closed = "closed"                # 已结清


class InspectionResult(str, enum.Enum):
    pass_ = "pass"
    fail = "fail"
    pending = "pending"


class ApprovalDecision(str, enum.Enum):
    echelon = "echelon"              # 梯次利用
    recycle = "recycle"              # 回收
    reinspect = "reinspect"          # 退回补检（旧放行单失效）


class ReleaseStatus(str, enum.Enum):
    active = "active"
    voided = "voided"                # 退回补检后失效
    superseded = "superseded"        # 被新版本替代


class PickingStatus(str, enum.Enum):
    waiting = "waiting"              # 待拣货
    corrected = "corrected"          # 已更正（放行单失效后）
    picked = "picked"
    cancelled = "cancelled"


class OutboundStatus(str, enum.Enum):
    created = "created"              # 出库单已建（限数量/用途/收货人）
    notified = "notified"            # 已通知下游
    shipped = "shipped"              # 已装车出库
    rejected = "rejected"            # 买家拒收 -> 退回隔离待复核
    recalled = "recalled"            # 召回
    returned = "returned"            # 退运
    signed = "signed"                # 已签收


class Disposition(str, enum.Enum):
    echelon = "echelon"
    recycle = "recycle"
    quarantine_review = "quarantine_review"


class ModuleStatus(str, enum.Enum):
    linked = "linked"                       # 已建立父子关系
    quarantine_review = "quarantine_review"  # 隔离待核（父子关系无法确认）
    reusable = "reusable"                   # 可复用库存
    pending_recycle = "pending_recycle"     # 待回收
    outbound = "outbound"                   # 已出库
    rejected_returned = "rejected_returned"  # 拒收退回隔离待复核


class WorkOrderStatus(str, enum.Enum):
    created = "created"
    in_progress = "in_progress"
    pending_verification = "pending_verification"  # 待核工单
    completed = "completed"


class QuarantineScope(str, enum.Enum):
    batch = "batch"     # 整批隔离
    single = "single"   # 单包隔离


class TransportEventType(str, enum.Enum):
    collision = "collision"   # 碰撞
    water = "water"           # 浸水
    thermal = "thermal"       # 热事件


# ---------- 安装与调试工作台 ----------

class ModuleModel(str, enum.Enum):
    F2 = "F2"   # 逆变器不支持，不得进入任何运行支路
    F3 = "F3"   # 唯一可运行固件


class BranchStatus(str, enum.Enum):
    planned = "planned"                 # 已规划，未安装
    installing = "installing"           # 安装扫码进行中
    locked = "locked"                   # 隔离锁定（如 G2 等待替换件），不得上电
    ready = "ready"                     # 安装完成、满足运行前置，待调试
    commissioning = "commissioning"     # 调试进行中（四步回执）
    accepted = "accepted"              # 工程师调试合格、业主已按支路验收


class CommissionStep(str, enum.Enum):
    insulation = "insulation"    # 绝缘
    comm = "comm"                # 通讯
    low_power = "low_power"      # 低功率
    load = "load"                # 带载（含功率阶梯读数与中止原因）


class StepResult(str, enum.Enum):
    pending = "pending"
    passed = "passed"
    failed = "failed"
    aborted = "aborted"          # 带载中途中止


class GroundingStatus(str, enum.Enum):
    pending = "pending"              # 未测
    first_failed = "first_failed"    # 首测失败：全场均不得上电，等待复测
    passed = "passed"                # 共用前置满足（首测一次通过或复测通过，历史见 GroundingCheck）
    retest_failed = "retest_failed"  # 复测未通过：两种安排都不得上电


class BindingState(str, enum.Enum):
    active = "active"            # 当前生效的安装绑定
    superseded = "superseded"    # 被替换/重绑取代（保留历史痕迹）


class AcceptanceStatus(str, enum.Enum):
    accepted = "accepted"        # 业主已签收该支路
    revoked = "revoked"          # 签收被撤销（仅允许未生效或本支路操作，不影响其他支路）


class PowerEventKind(str, enum.Enum):
    power_on = "power_on"        # 送电
    power_off = "power_off"      # 停电


class NotificationScope(str, enum.Enum):
    site_wide = "site_wide"      # 全场通知（一次调试窗口、三支路统一）
    branch = "branch"            # 仅相关支路通知（分批交接）
