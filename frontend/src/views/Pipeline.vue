<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { pipelineApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const router = useRouter()
const overview = ref<any>({})
const result = ref<any>(null)
const running = ref(false)
const form = reactive({ user: '', password: '', project_id: null as number | null })

const target = computed(() => overview.value.target || {})
const loginPath = computed(() => target.value.login_path || '登录接口')
const STAGES = computed(() => [
  { title: '主动录制登录接口', desc: `真实调用 ${loginPath.value}，流量落库（token/密码脱敏）` },
  { title: '归一化接口资产', desc: '录制的业务接口自动形成 Endpoint / Parameter / Schema' },
  { title: '复用抓包资产', desc: '浏览器抓到的同域名接口一并纳入回归范围' },
  { title: '生成业务断言用例', desc: '正向、错误密码、鉴权、必带头、结构、冒烟' },
  { title: '编排场景与计划', desc: `登录取 token → 注入 Authorization → 调用 ${target.value.biz_path || '业务接口'}` },
  { title: '执行用例与场景', desc: '执行引擎回放，token 只在运行时内存传递' },
  { title: '生成执行报告', desc: '执行明细、断言结果、耗时全部可追溯' },
])

const stageStatus = computed(() => {
  const steps = result.value?.steps || []
  return STAGES.value.map((s, i) => ({
    ...s,
    status: steps[i] ? (steps[i].status === 'warning' ? 'warning' : 'success') : 'wait',
    detail: steps[i]?.detail,
  }))
})

async function load() { overview.value = await pipelineApi.overview() }

async function run(mode: 'full' | 'record') {
  running.value = true
  result.value = null
  try {
    const payload: any = { mode }
    if (form.user.trim()) payload.user = form.user.trim()
    if (form.password) payload.password = form.password
    if (form.project_id) payload.project_id = form.project_id
    result.value = await pipelineApi.run(payload)
    const s = result.value?.summary
    if (mode === 'full') {
      ElMessage.success(s && s.failed === 0
        ? `链路完成：${s.total} 项结果全部通过`
        : `链路完成：通过 ${s?.passed ?? 0} / 失败 ${s?.failed ?? 0}，详见执行明细`)
    } else ElMessage.success('登录接口与业务接口已录制为资产')
    await load()
  } catch { /* 拦截器已提示服务端真实原因 */ }
  finally { running.value = false }
}

const executions = computed(() => result.value?.executions || [])
function flatResults() {
  const rows: any[] = []
  for (const ex of executions.value) {
    for (const r of ex.results || []) rows.push({ ...r, execution_no: ex.execution_no, batch: ex.id })
  }
  return rows
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">链路测试</h1>
        <div class="page-desc">以 {{ loginPath }} 为起点，一键跑通「录制 → 资产 → 用例 → 场景 → 执行 → 报告」完整闭环
          <span v-if="target.base_url"> ｜ 目标站点：{{ target.base_url }}</span>
        </div>
      </div>
      <div>
        <el-button v-if="user.can('editor')" :loading="running" @click="run('record')">仅录制登录接口</el-button>
        <el-button v-if="user.can('editor')" type="primary" :loading="running" @click="run('full')">运行完整链路</el-button>
      </div>
    </div>

    <div class="panel">
      <el-row :gutter="12">
        <el-col :span="6"><div class="stat"><span>链路项目</span><strong>{{ overview.project?.name || '尚未初始化' }}</strong></div></el-col>
        <el-col :span="6"><div class="stat"><span>接口资产</span><strong>{{ overview.chain_endpoints ?? 0 }}</strong></div></el-col>
        <el-col :span="6"><div class="stat"><span>链路用例</span><strong>{{ overview.chain_cases ?? 0 }}</strong></div></el-col>
        <el-col :span="6"><div class="stat"><span>历史执行</span><strong>{{ overview.executions ?? 0 }}</strong></div></el-col>
      </el-row>
      <div class="cred-row">
        <span class="label">链路凭据</span>
        <el-input v-model="form.user" name="chain-user" autocomplete="off" placeholder="用户名（留空用后端已配置凭据）" style="width:230px" />
        <el-input v-model="form.password" name="chain-secret" type="password" show-password autocomplete="new-password" placeholder="密码（留空用后端已配置凭据）" style="width:260px" />
        <span class="hint">凭据只在本次运行内存中使用，不写入用例、环境变量或日志。</span>
      </div>
    </div>

    <div class="panel mt-16">
      <div class="section-title">链路阶段</div>
      <el-steps :active="result?.steps?.length || 0" finish-status="success" align-center>
        <el-step v-for="s in stageStatus" :key="s.title" :title="s.title" :description="s.desc" :status="s.status === 'wait' ? 'wait' : s.status" />
      </el-steps>
    </div>

    <div class="panel mt-16" v-if="result">
      <div class="section-title">本次运行结果
        <el-tag v-if="result.summary" :type="result.summary.failed === 0 ? 'success' : 'danger'" size="small">
          通过 {{ result.summary.passed }} / 共 {{ result.summary.total }} · 失败 {{ result.summary.failed }}
        </el-tag>
      </div>
      <el-table :data="result.steps" size="small" class="mb-12">
        <el-table-column type="index" label="#" width="50" />
        <el-table-column prop="name" label="阶段" width="190" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }"><el-tag size="small" :type="row.status === 'success' ? 'success' : 'warning'">{{ row.status }}</el-tag></template>
        </el-table-column>
        <el-table-column label="明细"><template #default="{ row }"><code class="detail">{{ JSON.stringify(row.detail) }}</code></template></el-table-column>
      </el-table>

      <template v-if="executions.length">
        <div class="section-title">执行明细（{{ flatResults().length }} 条）</div>
        <el-table :data="flatResults()" size="small" max-height="420">
          <el-table-column prop="case_no" label="用例/步骤" width="210" />
          <el-table-column prop="case_name" label="名称" min-width="200" show-overflow-tooltip />
          <el-table-column label="结果" width="90">
            <template #default="{ row }"><el-tag size="small" :type="row.status === 'passed' ? 'success' : 'danger'">{{ row.status }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="status_code" label="HTTP" width="80" />
          <el-table-column prop="duration_ms" label="耗时(ms)" width="100" />
          <el-table-column label="断言" min-width="220">
            <template #default="{ row }">
              <span v-for="(a, i) in (row.assertion_details || [])" :key="i" class="assert" :class="a.passed ? 'ok' : 'bad'" :title="`${a.type} ${a.op} ${a.expected} / 实际 ${a.actual}`">{{ a.type }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="error_message" label="错误" min-width="180" show-overflow-tooltip />
        </el-table>
        <div class="mt-16">
          <el-button @click="router.push('/executions')">查看测试执行</el-button>
          <el-button @click="router.push('/reports')">查看测试报告</el-button>
          <el-button @click="router.push('/cases')">查看链路用例</el-button>
          <el-button @click="router.push('/scenarios')">查看业务场景</el-button>
        </div>
      </template>
    </div>

    <div class="panel mt-16" v-if="overview.recent?.length">
      <div class="section-title">最近执行记录</div>
      <el-table :data="overview.recent" size="small">
        <el-table-column prop="execution_no" label="执行编号" min-width="220" />
        <el-table-column prop="status" label="状态" width="110" />
        <el-table-column prop="pass_rate" label="通过率" width="110" />
        <el-table-column prop="started_at" label="开始时间" width="180" :formatter="$fmtCell" />
      </el-table>
    </div>
  </div>
</template>

<style scoped>
.stat { background: #f8fafc; border: 1px solid var(--border); border-radius: 6px; padding: 12px 14px; display: flex; flex-direction: column; gap: 6px; }
.stat span { font-size: 12px; color: var(--muted); }
.stat strong { font-size: 16px; }
.cred-row { display: flex; align-items: center; gap: 10px; margin-top: 14px; flex-wrap: wrap; }
.cred-row .label { font-size: 13px; font-weight: 600; }
.hint { color: var(--muted); font-size: 12px; }
.section-title { font-size: 14px; font-weight: 600; margin-bottom: 14px; display: flex; align-items: center; gap: 10px; }
.detail { font-size: 11px; color: var(--muted); word-break: break-all; }
.assert { display: inline-block; margin-right: 5px; padding: 1px 6px; border-radius: 4px; font-size: 11px; }
.assert.ok { background: #dcfce7; color: #166534; }
.assert.bad { background: #fee2e2; color: #991b1b; }
.mb-12 { margin-bottom: 12px; }
</style>
