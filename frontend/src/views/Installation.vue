<template>
  <div>
    <!-- 总览 -->
    <div class="panel">
      <h2>⚡ 安装与调试工作台（SITE-01）</h2>
      <p class="muted small">
        三条可独立隔离的直流支路分别接入逆变器输入；逆变器仅支持 F3，每支至少两台且固件须全部 F3 才能运行，F2 不得进入任何运行支路。
        接地为三支共用前置：首测失败全场禁上电，复测通过共用条件才满足，复测未通过两种安排都不得上电。
      </p>
      <div class="row" style="justify-content: space-between; align-items: center">
        <div class="kv">
          <span class="k">共用接地</span>
          <span><span class="tag" :class="tagClass(overview.grounding_status)">{{ GROUNDING_STATUS[overview.grounding_status] || '—' }}</span></span>
          <span class="k">当前可交付 F3</span>
          <span><b class="tag green">{{ overview.deliverable_f3_now }} 台</b>（满足运行门禁且未锁定的支路）</span>
        </div>
        <button class="secondary" @click="loadAll">刷新</button>
      </div>
      <div v-if="err" class="msg err" style="margin-top:10px">{{ err }}</div>
      <div v-if="msg" class="msg ok" style="margin-top:10px">{{ msg }}</div>
    </div>

    <!-- 方案对比 -->
    <div class="panel">
      <h2>🧭 两种调试安排对比（只读测算，不改业务数据）</h2>
      <table>
        <thead><tr><th>对比维度</th><th>安排 A：等替换件单窗口</th><th>安排 B：隔离 G2 分批验收</th></tr></thead>
        <tbody>
          <tr v-for="row in compare.comparison_table || []" :key="row.metric">
            <td>{{ row.metric }}</td>
            <td>{{ row.wait_single_window }}</td>
            <td>{{ row.isolate_g2_phased }}</td>
          </tr>
        </tbody>
      </table>
      <div class="grid cols-2" style="margin-top:10px">
        <p class="small muted">{{ compare.conclusion?.wait_single_window }}</p>
        <p class="small muted">{{ compare.conclusion?.isolate_g2_phased }}</p>
      </div>
      <p class="small" style="color:var(--primary-dark)"><b>建议：</b>{{ compare.conclusion?.recommendation }}</p>
    </div>

    <!-- 支路卡片 -->
    <div class="grid cols-3">
      <div class="panel" v-for="b in overview.branches || []" :key="b.id">
        <h2>
          支路 {{ b.branch_code }}
          <span class="tag" :class="tagClass(b.locked ? 'locked' : b.status)">{{ b.locked ? '隔离锁定' : BRANCH_STATUS[b.status] }}</span>
        </h2>
        <div class="kv small">
          <span class="k">逆变器输入</span><span class="mono">{{ b.inverter_input }}</span>
          <span class="k">F3 数量</span><span>{{ b.f3_count }}（最少 {{ b.min_modules }} 台）</span>
          <span class="k">四步回执</span>
          <span class="pill-list">
            <span v-for="s in steps" :key="s" class="tag" :class="receiptTag(b, s)">{{ COMMISSION_STEP[s] }}：{{ STEP_RESULT[b.receipts[s]] || '待签' }}</span>
          </span>
          <span class="k">业主验收</span>
          <span><span class="tag" :class="b.accepted ? 'green' : 'gray'">{{ b.accepted ? `已签收 ${b.accepted_capacity} 台` : '未签收' }}</span></span>
        </div>
        <div v-if="b.run_blockers.length" class="msg err small" style="margin:8px 0">
          <div v-for="(x, i) in b.run_blockers" :key="i">⛔ {{ x }}</div>
        </div>
        <div v-else class="msg ok small" style="margin:8px 0">✅ 满足运行门禁（全部 F3、数量达标）</div>
        <table>
          <thead><tr><th>槽位</th><th>模组</th><th>固件</th><th>线束/保护件</th></tr></thead>
          <tbody>
            <tr v-for="bd in b.bindings" :key="bd.slot_no">
              <td class="mono">{{ bd.slot_no }}</td>
              <td class="mono">{{ bd.module_serial }}</td>
              <td><span class="tag" :class="bd.module_model === 'F3' ? 'green' : 'red'">{{ bd.module_model }}</span></td>
              <td class="small">{{ bd.harness_no }} / {{ bd.protector_no }}</td>
            </tr>
          </tbody>
        </table>
        <div class="row" style="margin-top:10px">
          <button v-if="canInstall" class="secondary" @click="openComplete(b)">安装收尾</button>
          <button v-if="canEngineer" class="secondary" @click="toggleLock(b)">{{ b.locked ? '解锁' : '隔离锁定' }}</button>
          <button v-if="canEngineer" class="secondary" @click="power(b, 'power_on')">送电</button>
          <button v-if="canEngineer" class="ghost" @click="power(b, 'power_off')">停电</button>
          <button v-if="canEngineer" class="secondary" @click="openReceipt(b)">签回执</button>
          <button v-if="canOwner && !b.accepted" @click="acceptBranch(b)" :disabled="!b.commissioned_ok">业主签收</button>
          <button v-if="canOwner && b.accepted" class="danger" @click="revokeBranch(b)">撤销签收</button>
        </div>
      </div>
    </div>

    <!-- 安装队：模组登记 / 扫码绑定 / 替换 -->
    <div class="panel" v-if="canInstall">
      <h2>🛠 安装队作业</h2>
      <div class="grid cols-3">
        <div>
          <h3>登记模组（替换件可标记次日到场）</h3>
          <label>序列号</label><input v-model="modForm.serial_no" placeholder="如 F3-RPL-02" />
          <label style="margin-top:6px">固件</label>
          <select v-model="modForm.model"><option value="F3">F3</option><option value="F2">F2</option></select>
          <label style="margin-top:6px">到场状态</label>
          <select v-model="modForm.on_site"><option :value="true">已到场</option><option :value="false">次日到场（未到场不可安装）</option></select>
          <div class="row end" style="margin-top:8px"><button @click="registerModule">登记</button></div>
        </div>
        <div>
          <h3>扫码绑定（序列号/支路/槽位/线束/保护件）</h3>
          <label>模组序列号</label><input v-model="bindForm.module_serial" placeholder="已登记模组" />
          <label style="margin-top:6px">支路</label>
          <select v-model="bindForm.branch_code"><option v-for="b in overview.branches" :key="b.id" :value="b.branch_code">{{ b.branch_code }}</option></select>
          <div class="grid cols-3" style="margin-top:6px">
            <div><label>槽位</label><input v-model="bindForm.slot_no" placeholder="G2-S1" /></div>
            <div><label>线束</label><input v-model="bindForm.harness_no" placeholder="H-G2-N1" /></div>
            <div><label>保护件</label><input v-model="bindForm.protector_no" placeholder="PR-G2-N1" /></div>
          </div>
          <div class="row end" style="margin-top:8px"><button @click="scanBinding">扫码绑定</button></div>
        </div>
        <div>
          <h3>替换模组（旧绑定失效留痕并重绑，受影响测试重做）</h3>
          <div class="grid cols-2">
            <div><label>支路</label>
              <select v-model="replForm.branch_code"><option v-for="b in overview.branches" :key="b.id" :value="b.branch_code">{{ b.branch_code }}</option></select></div>
            <div><label>下线模组</label><input v-model="replForm.old_serial" placeholder="如 F2-G2-01" /></div>
            <div><label>新 F3 序列号</label><input v-model="replForm.new_serial" placeholder="如 F3-RPL-01" /></div>
            <div><label>新槽位</label><input v-model="replForm.slot_no" placeholder="G2-S1" /></div>
            <div><label>新线束</label><input v-model="replForm.harness_no" /></div>
            <div><label>新保护件</label><input v-model="replForm.protector_no" /></div>
          </div>
          <div class="row" style="margin-top:8px">
            <button class="secondary" @click="markArrived">标记替换件到场</button>
            <button class="danger" @click="replaceModule">执行替换重绑</button>
          </div>
        </div>
      </div>
    </div>

    <!-- 工程师：接地检查 -->
    <div class="panel" v-if="canEngineer">
      <h2>🟢 共用接地检查（三支前置）</h2>
      <div class="row">
        <select v-model="groundForm.attempt">
          <option value="first">首测</option>
          <option value="retest">复测（仅首测失败后允许）</option>
        </select>
        <select v-model="groundForm.passed">
          <option :value="true">通过</option>
          <option :value="false">不通过</option>
        </select>
        <input v-model.number="groundForm.resistance_ohm" placeholder="接地电阻 Ω" style="max-width:160px" />
        <button @click="submitGrounding">提交接地回执</button>
      </div>
      <table style="margin-top:10px">
        <thead><tr><th>次序</th><th>结论</th><th>电阻 Ω</th><th>时间</th><th>备注</th></tr></thead>
        <tbody>
          <tr v-for="g in grounding.checks || []" :key="g.id">
            <td>{{ g.attempt === 'first' ? '首测' : '复测' }}</td>
            <td><span class="tag" :class="g.passed ? 'green' : 'red'">{{ g.passed ? '通过' : '失败' }}</span></td>
            <td>{{ g.resistance_ohm }}</td>
            <td class="small">{{ fmt(g.created_at) }}</td>
            <td class="small">{{ g.note || '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 工程师：四步回执弹窗（内联面板） -->
    <div class="panel" v-if="canEngineer && receiptDraft.branch">
      <h2>📝 为支路 {{ receiptDraft.branch }} 签调试回执</h2>
      <div class="row">
        <select v-model="receiptDraft.step">
          <option v-for="s in steps" :key="s" :value="s">{{ COMMISSION_STEP[s] }}</option>
        </select>
        <select v-model="receiptDraft.result">
          <option value="passed">合格</option>
          <option value="failed">不合格</option>
          <option value="aborted">中途中止（须填原因）</option>
        </select>
        <button class="secondary" @click="receiptDraft.branch = ''">关闭</button>
        <button @click="submitReceipt">提交回执</button>
      </div>
      <div v-if="receiptDraft.step === 'load'">
        <h3>带载功率阶梯读数</h3>
        <table>
          <thead><tr><th>阶梯</th><th>目标功率 kW</th><th>实测 kW</th><th>电压 V</th><th>电流 A</th><th>温度 ℃</th><th>正常</th><th></th></tr></thead>
          <tbody>
            <tr v-for="(r, i) in receiptDraft.ladder" :key="i">
              <td><input v-model.number="r.step_no" style="width:60px" /></td>
              <td><input v-model.number="r.target_power_kw" /></td>
              <td><input v-model.number="r.measured_power_kw" /></td>
              <td><input v-model.number="r.voltage_v" /></td>
              <td><input v-model.number="r.current_a" /></td>
              <td><input v-model.number="r.temp_c" /></td>
              <td><select v-model="r.ok"><option :value="true">是</option><option :value="false">否</option></select></td>
              <td><button class="ghost" @click="receiptDraft.ladder.splice(i, 1)">删</button></td>
            </tr>
          </tbody>
        </table>
        <div class="row" style="margin-top:8px">
          <button class="secondary" @click="addLadderRow">增加阶梯</button>
        </div>
      </div>
      <div style="margin-top:8px">
        <label>中止原因（aborted 时必填，售后据此区分现场范围）</label>
        <input v-model="receiptDraft.abort_reason" placeholder="如 50% 阶梯温升异常，中止带载" />
      </div>
    </div>

    <!-- 停送电与通知、回执历史 -->
    <div class="grid cols-2">
      <div class="panel">
        <h2>🔌 停送电记录（{{ powerEvents.length }}）</h2>
        <table>
          <thead><tr><th>支路</th><th>动作</th><th>原因</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="e in powerEvents" :key="e.id">
              <td>{{ branchCode(e.branch_id) }}</td>
              <td><span class="tag" :class="e.kind === 'power_on' ? 'green' : 'gray'">{{ POWER_KIND[e.kind] }}</span></td>
              <td class="small">{{ e.reason || '—' }}</td>
              <td class="small">{{ fmt(e.created_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="panel">
        <h2>🔔 现场通知（{{ notifications.length }}）</h2>
        <div class="row" v-if="canEngineer || canOwner" style="margin-bottom:8px">
          <select v-model="noteForm.scope" style="max-width:140px">
            <option value="site_wide">全场通知</option>
            <option value="branch">单支路通知</option>
          </select>
          <select v-model="noteForm.branch_code" :disabled="noteForm.scope === 'site_wide'" style="max-width:120px">
            <option :value="null">（全场）</option>
            <option v-for="b in overview.branches" :key="b.id" :value="b.branch_code">{{ b.branch_code }}</option>
          </select>
          <input v-model="noteForm.message" placeholder="通知内容" />
          <button @click="sendNotification">发送</button>
        </div>
        <table>
          <thead><tr><th>范围</th><th>内容</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="n in notifications" :key="n.id">
              <td><span class="tag" :class="n.scope === 'site_wide' ? 'amber' : ''">{{ NOTIFY_SCOPE[n.scope] }}{{ n.branch_id ? ' ' + branchCode(n.branch_id) : '' }}</span></td>
              <td class="small">{{ n.message }}</td>
              <td class="small">{{ fmt(n.created_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="panel">
      <h2>📚 调试回执历史（{{ receipts.length }}）</h2>
      <table>
        <thead><tr><th>支路</th><th>步骤</th><th>结论</th><th>状态</th><th>中止原因</th><th>阶梯数</th><th>时间</th></tr></thead>
        <tbody>
          <tr v-for="r in receipts" :key="r.id">
            <td>{{ branchCode(r.branch_id) }}</td>
            <td>{{ COMMISSION_STEP[r.step] }}</td>
            <td><span class="tag" :class="tagClass(r.result)">{{ STEP_RESULT[r.result] }}</span></td>
            <td><span class="tag" :class="r.voided ? 'red' : 'green'">{{ r.voided ? '已失效待重做' : '生效' }}</span></td>
            <td class="small">{{ r.abort_reason || '—' }}</td>
            <td>{{ r.ladder.length }}</td>
            <td class="small">{{ fmt(r.created_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api, store } from '../api'
import {
  BRANCH_STATUS, COMMISSION_STEP, GROUNDING_STATUS, NOTIFY_SCOPE,
  POWER_KIND, STEP_RESULT, tagClass,
} from '../statusLabels'

const PROJECT = 'SITE-01'
const steps = ['insulation', 'comm', 'low_power', 'load']
const overview = ref({})
const compare = ref({})
const grounding = ref({ checks: [] })
const powerEvents = ref([])
const notifications = ref([])
const receipts = ref([])
const err = ref('')
const msg = ref('')

const canInstall = computed(() => store.hasRole('installer', 'admin'))
const canEngineer = computed(() => store.hasRole('engineer', 'admin'))
const canOwner = computed(() => store.hasRole('owner', 'admin'))

const modForm = reactive({ serial_no: '', model: 'F3', on_site: true })
const bindForm = reactive({ module_serial: '', branch_code: 'G1', slot_no: '', harness_no: '', protector_no: '' })
const replForm = reactive({ branch_code: 'G2', old_serial: '', new_serial: '', slot_no: '', harness_no: '', protector_no: '' })
const groundForm = reactive({ attempt: 'first', passed: true, resistance_ohm: 0.5 })
const noteForm = reactive({ scope: 'site_wide', branch_code: null, message: '' })
const receiptDraft = reactive({ branch: '', step: 'insulation', result: 'passed', abort_reason: '', ladder: [] })

function flash(m) { msg.value = m; err.value = ''; setTimeout(() => { msg.value = '' }, 4000) }
function fail(e) { err.value = e.message; msg.value = '' }
function fmt(t) { return t ? t.slice(0, 16).replace('T', ' ') : '—' }
function branchCode(id) { return (overview.value.branches || []).find(b => b.id === id)?.branch_code || '—' }
function receiptTag(b, s) { return b.receipts[s] === 'passed' ? 'green' : (b.receipts[s] ? 'red' : 'gray') }

async function loadAll() {
  try {
    overview.value = await api.get(`/api/installation/projects/${PROJECT}/overview`)
    compare.value = await api.get(`/api/installation/arrangements/${PROJECT}/compare`)
    grounding.value = await api.get(`/api/installation/grounding/${PROJECT}`)
    powerEvents.value = await api.get(`/api/installation/power-events/${PROJECT}`)
    notifications.value = await api.get(`/api/installation/notifications/${PROJECT}`)
    receipts.value = await api.get(`/api/installation/receipts/${PROJECT}`)
  } catch (e) { fail(e) }
}
onMounted(loadAll)

async function call(promise, ok) {
  try { await promise; flash(ok); await loadAll() } catch (e) { fail(e) }
}

function registerModule() {
  call(api.post('/api/installation/modules', { project_no: PROJECT, ...modForm }), `模组 ${modForm.serial_no} 已登记`)
    .then(() => { modForm.serial_no = '' })
}
function scanBinding() {
  call(api.post('/api/installation/bindings', { project_no: PROJECT, ...bindForm }), '扫码绑定成功')
}
function markArrived() {
  call(api.post('/api/installation/modules/arrived', { serial_no: replForm.new_serial }), `替换件 ${replForm.new_serial} 已标记到场`)
}
function replaceModule() {
  call(api.post('/api/installation/replace', { project_no: PROJECT, ...replForm }), '替换完成：旧绑定失效留痕，受影响测试须重做')
}
function openComplete(b) {
  call(api.post('/api/installation/complete-installation', { project_no: PROJECT, branch_code: b.branch_code }),
    `${b.branch_code} 安装收尾，转待调试`)
}
function toggleLock(b) {
  const locked = !b.locked
  call(api.post('/api/installation/lock', { project_no: PROJECT, branch_code: b.branch_code, locked, reason: locked ? '隔离待复核/等替换件' : '' }),
    `${b.branch_code} ${locked ? '已隔离锁定' : '已解锁'}`)
}
function power(b, kind) {
  call(api.post('/api/installation/power', { project_no: PROJECT, branch_code: b.branch_code, kind, reason: '现场调试窗口' }),
    `${b.branch_code} ${kind === 'power_on' ? '送电' : '停电'}指令已处理（被门禁拦截时会提示）`)
}
function openReceipt(b) {
  receiptDraft.branch = b.branch_code
  receiptDraft.step = 'insulation'
  receiptDraft.result = 'passed'
  receiptDraft.abort_reason = ''
  receiptDraft.ladder = b.branch_code ? defaultLadder() : []
}
function defaultLadder() {
  return [
    { step_no: 1, target_power_kw: 25, measured_power_kw: 24.8, voltage_v: 700, current_a: 36, temp_c: 32, ok: true },
    { step_no: 2, target_power_kw: 50, measured_power_kw: 49.7, voltage_v: 698, current_a: 72, temp_c: 38, ok: true },
    { step_no: 3, target_power_kw: 100, measured_power_kw: 99.2, voltage_v: 695, current_a: 144, temp_c: 45, ok: true },
  ]
}
function addLadderRow() {
  const n = receiptDraft.ladder.length + 1
  receiptDraft.ladder.push({ step_no: n, target_power_kw: 0, measured_power_kw: 0, voltage_v: 0, current_a: 0, temp_c: 0, ok: true })
}
function submitReceipt() {
  const body = {
    project_no: PROJECT, branch_code: receiptDraft.branch, step: receiptDraft.step,
    result: receiptDraft.result, abort_reason: receiptDraft.abort_reason || null,
    ladder: receiptDraft.step === 'load' ? receiptDraft.ladder : [],
  }
  call(api.post('/api/installation/receipts', body), '调试回执已提交').then(() => { receiptDraft.branch = '' })
}
function submitGrounding() {
  call(api.post('/api/installation/grounding', { project_no: PROJECT, ...groundForm }), '接地回执已提交')
}
function acceptBranch(b) {
  call(api.post('/api/installation/acceptances', { project_no: PROJECT, branch_code: b.branch_code, note: '业主按支路签收' }),
    `${b.branch_code} 业主已签收 ${b.f3_count} 台 F3`)
}
function revokeBranch(b) {
  call(api.post('/api/installation/acceptances/revoke', { project_no: PROJECT, branch_code: b.branch_code, reason: '业主退回本支路复核' }),
    `${b.branch_code} 签收已撤销（不影响其他支路）`)
}
function sendNotification() {
  const body = { project_no: PROJECT, scope: noteForm.scope, branch_code: noteForm.scope === 'branch' ? noteForm.branch_code : null, message: noteForm.message }
  call(api.post('/api/installation/notifications', body), '通知已发送').then(() => { noteForm.message = '' })
}
</script>
