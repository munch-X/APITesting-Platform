<script setup lang="ts">
import { onMounted, nextTick, ref } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { systemApi, reportApi } from '@/api'

const router = useRouter()
const counts = ref<Record<string, number>>({})
const recent = ref<any[]>([])
const trend = ref<any[]>([])
const categories = ref<Record<string, number>>({})
const failures = ref<any[]>([])
const trendChart = ref<HTMLElement | null>(null)
const categoryChart = ref<HTMLElement | null>(null)

// 统计卡片与页面路由一一对应，点击即可进入对应模块
const cards = [
  { key: 'projects', label: '项目', icon: 'Folder', color: '#2563eb', path: '/projects' },
  { key: 'endpoints', label: '接口资产', icon: 'Grid', color: '#7c3aed', path: '/endpoints' },
  { key: 'flows', label: '原始流量', icon: 'Connection', color: '#0891b2', path: '/flows' },
  { key: 'cases', label: '测试用例', icon: 'Document', color: '#d97706', path: '/cases' },
  { key: 'executions', label: '执行记录', icon: 'VideoPlay', color: '#16a34a', path: '/executions' },
  { key: 'capture_sessions', label: '录制会话', icon: 'VideoCamera', color: '#db2777', path: '/capture' },
]

async function load() {
  const [dash, tr, fails] = await Promise.all([
    systemApi.dashboard() as any,
    reportApi.trend({ days: 30 }) as any,
    reportApi.failures({ limit: 5 }) as any,
  ])
  counts.value = dash.counts || {}
  recent.value = dash.recent_executions || []
  categories.value = dash.endpoint_categories || {}
  failures.value = fails || []
  trend.value = tr || []
  await nextTick()
  renderCharts()
}

function renderCharts() {
  if (trendChart.value) {
    const chart = echarts.init(trendChart.value)
    chart.setOption({
      tooltip: { trigger: 'axis' },
      grid: { left: 40, right: 20, top: 30, bottom: 30 },
      xAxis: { type: 'category', data: trend.value.map((x) => x.execution_no.slice(-12)) },
      yAxis: { type: 'value', min: 0, max: 100, name: '通过率%' },
      series: [{ name: '通过率', type: 'line', smooth: true, areaStyle: {}, data: trend.value.map((x) => x.pass_rate) }],
    })
    window.addEventListener('resize', () => chart.resize())
  }
  if (categoryChart.value) {
    const chart = echarts.init(categoryChart.value)
    chart.setOption({
      tooltip: { trigger: 'item' },
      series: [{
        type: 'pie', radius: ['40%', '70%'],
        data: Object.entries(categories.value).map(([name, value]) => ({ name, value })),
        label: { formatter: '{b}: {c}' },
      }],
    })
    window.addEventListener('resize', () => chart.resize())
  }
}

function openExecution(row: any) {
  router.push({ path: '/reports', query: { execution_id: row.id } })
}

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">工作台</h1><div class="page-desc">平台核心资产与执行概览（数据来自真实数据库）</div></div>
      <el-button @click="load">刷新</el-button>
    </div>

    <el-row :gutter="14">
      <el-col v-for="card in cards" :key="card.key" :span="4">
        <el-card shadow="never" class="stat-card clickable" @click="router.push(card.path)">
          <div class="stat-icon" :style="{ background: card.color }"><el-icon><component :is="card.icon" /></el-icon></div>
          <div><div class="stat-value">{{ counts[card.key] ?? '-' }}</div><div class="stat-label">{{ card.label }}</div></div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="14" style="margin-top:14px">
      <el-col :span="16">
        <el-card shadow="never"><template #header>最近执行<span class="muted" style="font-size:12px;margin-left:8px">点击行查看报告</span></template>
          <el-table :data="recent" size="small" empty-text="暂无执行记录" class="clickable-table" @row-click="openExecution">
            <el-table-column prop="execution_no" label="执行编号" width="210" />
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="row.status === 'passed' ? 'success' : 'danger'" size="small">{{ row.status }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="total" label="用例数" width="90" />
            <el-table-column prop="failed" label="失败" width="80" />
            <el-table-column prop="pass_rate" label="通过率" width="100"><template #default="{ row }">{{ row.pass_rate }}%</template></el-table-column>
            <el-table-column prop="created_at" label="时间" width="180" :formatter="$fmtCell" />
          </el-table>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never"><template #header>接口业务分类</template>
          <div ref="categoryChart" style="height:220px"></div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="14" style="margin-top:14px">
      <el-col :span="16">
        <el-card shadow="never"><template #header>通过率趋势（近 30 天）</template>
          <div ref="trendChart" style="height:240px"></div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never"><template #header>失败接口 TOP5</template>
          <el-table :data="failures" size="small" empty-text="暂无失败">
            <el-table-column prop="endpoint" label="接口" />
            <el-table-column prop="fail_count" label="失败次数" width="90" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.stat-card { display: flex; align-items: center; gap: 14px; }
.stat-icon { width: 42px; height: 42px; border-radius: 10px; color: #fff; display: grid; place-items: center; font-size: 20px; }
.stat-value { font-size: 24px; font-weight: 700; line-height: 1.1; }
.stat-label { color: var(--muted); font-size: 12px; margin-top: 4px; }
.clickable { cursor: pointer; transition: box-shadow .15s, transform .15s; }
.clickable:hover { box-shadow: 0 4px 16px rgba(37, 99, 235, .16); transform: translateY(-2px); }
.clickable-table :deep(.el-table__row) { cursor: pointer; }
</style>
