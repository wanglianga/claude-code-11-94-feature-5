export const PACK_STATUS = {
  received: '接收',
  quarantined: '隔离',
  dismantling: '拆解',
  pending_inspection: '待检',
  pending_approval: '待审批',
  reusable: '可复用',
  pending_recycle: '待回收',
  outbound: '已出库',
}

export const APPROVAL_STATUS = { active: '有效', voided: '已失效', superseded: '已替代' }
export const DECISION = { echelon: '梯次利用', recycle: '回收', reinspect: '退回补检' }
export const PICKING_STATUS = { waiting: '待拣货', corrected: '已更正', picked: '已拣货', cancelled: '已取消' }
export const OUTBOUND_STATUS = {
  created: '已建单', notified: '已通知买家', shipped: '已装车',
  rejected: '买家拒收', recalled: '召回', returned: '退运', signed: '已签收',
}
export const MODULE_STATUS = {
  linked: '已建立父子关系', quarantine_review: '隔离待核', reusable: '可复用',
  pending_recycle: '待回收', outbound: '已出库', rejected_returned: '拒收退回待复核',
}
export const EVENT_TYPE = { collision: '碰撞', water: '浸水', thermal: '热事件' }
export const WO_STATUS = {
  created: '已创建', in_progress: '进行中', pending_verification: '待核（挂起）', completed: '已完成',
}

// 安装与调试工作台
export const ROLE_NAMES_EXTRA = {
  installer: '安装队', engineer: '调试工程师', owner: '业主',
}
export const MODULE_MODEL = { F2: 'F2（逆变器不支持）', F3: 'F3（唯一可运行）' }
export const BRANCH_STATUS = {
  planned: '已规划', installing: '安装中', locked: '隔离锁定',
  ready: '待调试', commissioning: '调试中', accepted: '已验收',
}
export const GROUNDING_STATUS = {
  pending: '未检查', first_failed: '首测失败（全场禁上电）',
  passed: '共用前置合格', retest_failed: '复测未通过（全场禁上电）',
}
export const COMMISSION_STEP = { insulation: '绝缘', comm: '通讯', low_power: '低功率', load: '带载' }
export const STEP_RESULT = { passed: '合格', failed: '不合格', aborted: '中途中止', pending: '待签' }
export const BINDING_STATE = { active: '生效', superseded: '已替换失效' }
export const ACCEPTANCE_STATUS = { accepted: '已签收', revoked: '已撤销' }
export const POWER_KIND = { power_on: '送电', power_off: '停电' }
export const NOTIFY_SCOPE = { site_wide: '全场通知', branch: '单支路通知' }

export function tagClass(status) {
  if (['quarantined', 'voided', 'corrected', 'rejected', 'fail', 'pending_verification',
    'first_failed', 'retest_failed', 'locked', 'aborted', 'failed', 'superseded', 'revoked'].includes(status)) return 'red'
  if (['reusable', 'picked', 'signed', 'pass', 'completed', 'linked', 'passed', 'accepted', 'active'].includes(status)) return 'green'
  if (['pending_approval', 'pending_inspection', 'waiting', 'notified', 'created', 'dismantling', 'received', 'in_progress',
    'installing', 'ready', 'commissioning', 'pending'].includes(status)) return 'amber'
  if (['outbound', 'shipped', 'recalled', 'returned', 'closed', 'planned'].includes(status)) return 'gray'
  return ''
}
