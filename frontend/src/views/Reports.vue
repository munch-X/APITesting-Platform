<script setup lang="ts">
import { nextTick, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { reportApi, aiApi } from '@/api'

const route = useRoute()
const summary = ref<any>({})
const trend = ref<any[]>([])
const failures = ref<any[]>([])
const rows = ref<any[]>([])
const total = ref(0)
const query = reactive<any>({ page: 1, page_size: 20 })
const detail = ref<any>({})
const drawer = ref(false)
const aiSummary = ref('')
const trendEl = ref<HTMLElement | null>(null)

async function load() {
  const [s, t, f, list] = await Promise.all([
    reportApi.summary({}), reportApi.trend({ days: 30 }), reportApi.failures({ limit: 10 }), reportApi.list(query),
  ]) as any[]
  summary.value = s; trend.value = t; failures.value = f; rows.value = list.items; total.value = list.total
  await nextTick(); render()
}
function render() {
  if (!trendEl.value) return
  const chart = echarts.init(trendEl.value)
  chart.setOption({
    tooltip: { trigger: 'axis' },
    legend: { data: ['通过率', '失败数'] },
    grid: { left: 45, right: 45, top: 35, bottom: 30 },
    xAxis: { type: 'category', data: trend.value.map((x) => x.execution_no.slice(-12)) },
    yAxis: [{ type: 'value', min: 0, max: 100, name: '%' }, { type: 'value', name: '失败' }],
    series: [
      { name: '通过率', type: 'line', smooth: true, data: trend.value.map((x) => x.pass_rate) },
      { name: '失败数', type: 'bar', yAxisIndex: 1, data: trend.value.map((x) => x.failed), itemStyle: { color: '#ef4444' } },
    ],
  })
  window.addEventListener('resize', () => chart.resize())
}
async function open(id: number) { detail.value = await reportApi.detail(id); drawer.value = true }
async function ai(id: number) { const r: any = await aiApi.executionSummary(id); aiSummary.value = r.summary; ElMessage.success('AI 摘要已生成（需人工复核）') }
async function download(id: number, format: string) {
  try {
    const blob: Blob = await reportApi.download(id, format)
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `report_${id}.${format === 'excel' ? 'xlsx' : 'html'}`
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch { /* 错误提示由统一拦截器处理 */ }
}

onMounted(async () => {
  await load()
  if (route.query.execution_id) open(Number(route.query.execution_id))
})
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">测试报告</h1><div class="page-desc">执行总数、通过率、响应时间、覆盖率与失败排名，支持 HTML / Excel 导出</div></div>
      <el-button @click="load">刷新</el-button>
    </div>

    <div class="stat-grid">
      <div class="stat-card"><div class="label">原始流量</div><div class="value">{{ summary.flows ?? '-' }}</div></div>
      <div class="stat-card"><div class="label">接口资产</div><div class="value">{{ summary.endpoints ?? '-' }}</div></div>
      <div class="stat-card"><div class="label">测试用例</div><div class="value">{{ summary.cases ?? '-' }}</div></div>
      <div class="stat-card"><div class="label">平均通过率</div><div class="value">{{ summary.avg_pass_rate ?? '-' }}%</div></div>
      <div class="stat-card"><div class="label">接口覆盖率</div><div class="value">{{ summary.endpoint_coverage ?? '-' }}%</div></div>
    </div>

    <el-row :gutter="14" class="mt-16">
      <el-col :span="16"><el-card shadow="never"><template #header>执行趋势</template><div ref="trendEl" style="height:260px"></div></el-card></el-col>
      <el-col :span="8"><el-card shadow="never"><template #header>失败接口排名</template>
        <el-table :data="failures" size="small" empty-text="暂无失败">
          <el-table-column type="index" label="#" width="50" />
          <el-table-column prop="endpoint" label="接口" min-width="180" />
          <el-table-column prop="fail_count" label="次数" width="80" />
        </el-table>
      </el-card></el-col>
    </el-row>

    <el-card shadow="never" class="mt-16" header="执行报告列表">
      <el-table :data="rows" size="small">
        <el-table-column prop="execution_no" label="执行编号" width="220" />
        <el-table-column prop="status" label="状态" width="100"><template #default="{ row }"><el-tag size="small" :type="row.status === 'passed' ? 'success' : 'danger'">{{ row.status }}</el-tag></template></el-table-column>
        <el-table-column prop="total" label="总数" width="80" />
        <el-table-column prop="passed" label="通过" width="80" />
        <el-table-column prop="failed" label="失败" width="80" />
        <el-table-column prop="pass_rate" label="通过率" width="95"><template #default="{ row }">{{ row.pass_rate }}%</template></el-table-column>
        <el-table-column label="平均/P95" width="140"><template #default="{ row }">{{ row.avg_duration_ms?.toFixed(0) }} / {{ row.p95_duration_ms?.toFixed(0) }} ms</template></el-table-column>
        <el-table-column label="操作" width="260" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="open(row.id)">详情</el-button>
            <el-button link @click="ai(row.id)">AI 摘要</el-button>
            <el-button link @click="download(row.id, 'html')">HTML</el-button>
            <el-button link @click="download(row.id, 'excel')">Excel</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </el-card>

    <el-drawer v-model="drawer" title="执行报告详情" size="70%">
      <template v-if="detail.id">
        <div class="stat-grid">
          <div class="stat-card"><div class="label">总数</div><div class="value">{{ detail.total }}</div></div>
          <div class="stat-card"><div class="label">通过</div><div class="value" style="color:var(--success)">{{ detail.passed }}</div></div>
          <div class="stat-card"><div class="label">失败</div><div class="value" style="color:var(--danger)">{{ detail.failed }}</div></div>
          <div class="stat-card"><div class="label">通过率</div><div class="value">{{ detail.pass_rate }}%</div></div>
          <div class="stat-card"><div class="label">P95</div><div class="value">{{ detail.p95_duration_ms?.toFixed(0) }}</div></div>
        </div>
        <div v-if="aiSummary" class="panel mt-16"><strong>AI 摘要（需人工复核）：</strong><p class="pre-line">{{ aiSummary }}</p></div>
        <el-table :data="detail.results || []" size="small" class="mt-16">
          <el-table-column prop="case_no" label="编号" width="160" />
          <el-table-column prop="case_name" label="用例" min-width="220" />
          <el-table-column prop="status" label="状态" width="90" />
          <el-table-column prop="duration_ms" label="耗时" width="90" />
          <el-table-column prop="error_message" label="错误" min-width="220" show-overflow-tooltip />
        </el-table>
      </template>
    </el-drawer>
  </div>
</template>
