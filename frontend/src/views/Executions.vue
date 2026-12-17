<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { execApi, caseApi, suiteApi, scenarioApi, envApi } from '@/api'
import { useRouter } from 'vue-router'

const router = useRouter()
const rows = ref<any[]>([])
const cases = ref<any[]>([])
const suites = ref<any[]>([])
const scenarios = ref<any[]>([])
const envs = ref<any[]>([])
const total = ref(0)
const query = reactive<any>({ page: 1, page_size: 20, status: '' })
const runDialog = ref(false)
const runForm = reactive<any>({ mode: 'cases', case_ids: [], suite_id: null, scenario_id: null, environment_id: null })
const running = ref(false)
const detail = ref<any>({})
const drawer = ref(false)
const logs = ref<any[]>([])

async function load() {
  const [list, cs, ss, sc, es] = await Promise.all([
    execApi.list(query), caseApi.list({ page: 1, page_size: 500 }), suiteApi.list({ page: 1, page_size: 200 }),
    scenarioApi.list({ page: 1, page_size: 200 }), envApi.list({ page: 1, page_size: 200 }),
  ]) as any[]
  rows.value = list.items; total.value = list.total
  // 登录取 token 的用例置顶，保证多选后按选择顺序执行时参数关联可用；
  // 用通用特征识别而非固定用例编号，切换测试产品后依然生效
  const isLoginCase = (c: any) => /login[-_]?0*1/i.test(c.case_no || '') || /登录/.test(c.name || '')
  cases.value = [...cs.items].sort((a: any, b: any) => (isLoginCase(b) ? 1 : 0) - (isLoginCase(a) ? 1 : 0))
  suites.value = ss.items; scenarios.value = sc.items; envs.value = es.items
}
async function run() {
  running.value = true
  try {
    const payload: any = { environment_id: runForm.environment_id || undefined }
    if (runForm.mode === 'cases') {
      if (!runForm.case_ids.length) { ElMessage.warning('请选择用例'); return }
      payload.case_ids = runForm.case_ids
    } else if (runForm.mode === 'suite') {
      if (!runForm.suite_id) { ElMessage.warning('请选择测试计划'); return }
      payload.suite_id = runForm.suite_id
    } else {
      if (!runForm.scenario_id) { ElMessage.warning('请选择业务场景'); return }
      payload.scenario_id = runForm.scenario_id
    }
    const result: any = await execApi.run(payload)
    ElMessage.success(`执行完成：通过 ${result.passed} / 失败 ${result.failed}`)
    runDialog.value = false
    load()
  } finally { running.value = false }
}
async function open(id: number) {
  const [d, l] = await Promise.all([execApi.detail(id), execApi.logs(id, { page: 1, page_size: 100 })]) as any[]
  detail.value = d; logs.value = l.items; drawer.value = true
}
function statusTag(status: string) {
  return status === 'passed' ? 'success' : status === 'running' ? 'warning' : 'danger'
}
onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">测试执行</h1><div class="page-desc">执行引擎支持参数关联、断言与失败原因持久化</div></div>
      <el-button type="primary" @click="runDialog = true">发起执行</el-button>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-select v-model="query.status" placeholder="状态" clearable style="width:140px" @change="load">
          <el-option v-for="s in ['passed','failed','error','running']" :key="s" :label="s" :value="s" />
        </el-select>
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" size="small">
        <el-table-column prop="execution_no" label="执行编号" width="230" />
        <el-table-column prop="status" label="状态" width="100"><template #default="{ row }"><el-tag :type="statusTag(row.status)" size="small">{{ row.status }}</el-tag></template></el-table-column>
        <el-table-column prop="total" label="总数" width="80" />
        <el-table-column prop="passed" label="通过" width="80" />
        <el-table-column prop="failed" label="失败" width="80" />
        <el-table-column prop="pass_rate" label="通过率" width="100"><template #default="{ row }">{{ row.pass_rate }}%</template></el-table-column>
        <el-table-column label="平均/P95" width="150"><template #default="{ row }">{{ row.avg_duration_ms?.toFixed(0) }} / {{ row.p95_duration_ms?.toFixed(0) }} ms</template></el-table-column>
        <el-table-column prop="trigger" label="触发" width="90" />
        <el-table-column prop="started_at" label="开始时间" width="180" :formatter="$fmtCell" />
        <el-table-column label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="open(row.id)">详情</el-button>
            <el-button link @click="router.push({ path: '/reports', query: { execution_id: row.id } })">报告</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-dialog v-model="runDialog" title="发起测试执行" width="640px">
      <el-form label-width="110px">
        <el-form-item label="执行方式">
          <el-radio-group v-model="runForm.mode">
            <el-radio-button value="cases">指定用例</el-radio-button>
            <el-radio-button value="suite">测试计划</el-radio-button>
            <el-radio-button value="scenario">业务场景</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="选择用例" v-if="runForm.mode === 'cases'">
          <el-select v-model="runForm.case_ids" multiple filterable style="width:100%" placeholder="多选用例">
            <el-option v-for="c in cases" :key="c.id" :label="`${c.case_no} ${c.name}`" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="测试计划" v-if="runForm.mode === 'suite'">
          <el-select v-model="runForm.suite_id" style="width:100%"><el-option v-for="s in suites" :key="s.id" :label="s.name" :value="s.id" /></el-select>
        </el-form-item>
        <el-form-item label="业务场景" v-if="runForm.mode === 'scenario'">
          <el-select v-model="runForm.scenario_id" style="width:100%"><el-option v-for="s in scenarios" :key="s.id" :label="s.name" :value="s.id" /></el-select>
        </el-form-item>
        <el-form-item label="执行环境">
          <el-select v-model="runForm.environment_id" clearable style="width:100%" placeholder="不选择则使用用例内配置">
            <el-option v-for="e in envs" :key="e.id" :label="`${e.name} ${e.base_url}`" :value="e.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="runDialog = false">取消</el-button><el-button type="primary" :loading="running" @click="run">开始执行</el-button></template>
    </el-dialog>

    <el-drawer v-model="drawer" title="执行详情" size="70%">
      <el-descriptions :column="4" border size="small" v-if="detail.id">
        <el-descriptions-item label="编号">{{ detail.execution_no }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ detail.status }}</el-descriptions-item>
        <el-descriptions-item label="通过率">{{ detail.pass_rate }}%</el-descriptions-item>
        <el-descriptions-item label="P95">{{ detail.p95_duration_ms }} ms</el-descriptions-item>
      </el-descriptions>
      <el-tabs class="mt-16">
        <el-tab-pane :label="`用例结果 (${detail.results?.length || 0})`">
          <el-table :data="detail.results || []" size="small">
            <el-table-column prop="case_no" label="编号" width="160" />
            <el-table-column prop="case_name" label="用例" min-width="200" show-overflow-tooltip />
            <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag :type="statusTag(row.status)" size="small">{{ row.status }}</el-tag></template></el-table-column>
            <el-table-column prop="status_code" label="状态码" width="85" />
            <el-table-column prop="duration_ms" label="耗时" width="85" />
            <el-table-column prop="error_message" label="失败原因" min-width="220" show-overflow-tooltip />
          </el-table>
        </el-tab-pane>
        <el-tab-pane :label="`执行日志 (${logs.length})`">
          <div class="log-line" v-for="l in logs" :key="l.id"><el-tag :type="l.level === 'ERROR' ? 'danger' : 'info'" size="small">{{ l.level }}</el-tag> {{ l.message }}</div>
        </el-tab-pane>
      </el-tabs>
    </el-drawer>
  </div>
</template>

<style scoped>
.log-line { padding: 4px 0; font-family: Menlo, Consolas, monospace; font-size: 12px; }
</style>
