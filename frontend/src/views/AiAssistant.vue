<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { aiApi, endpointApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const endpoints = ref<any[]>([])
const selected = ref<number | null>(null)
const statusInfo = ref<any>({})
const analysis = ref<any>(null)
const candidates = ref<any[]>([])
const checked = ref<string[]>([])
const scenarioChains = ref<any[]>([])
const confirmExpectations = ref(false)
const activeTab = ref('analyze')

async function load() {
  const [eps, st] = await Promise.all([endpointApi.list({ page: 1, page_size: 300 }), aiApi.status()]) as any[]
  endpoints.value = eps.items; statusInfo.value = st
}
async function analyze() {
  if (!selected.value) { ElMessage.warning('请选择接口'); return }
  analysis.value = await aiApi.analyze(selected.value)
  ElMessage.success('分析完成：所有结论需人工复核')
}
async function loadCandidates() {
  if (!selected.value) { ElMessage.warning('请选择接口'); return }
  const r: any = await aiApi.candidates(selected.value)
  candidates.value = r.candidates || []
  checked.value = []
}
async function apply() {
  if (!checked.value.length) { ElMessage.warning('请勾选已审核的候选用例'); return }
  const r: any = await aiApi.apply(selected.value, { candidates: candidates.value, reviewed_names: checked.value, confirm_expectations: confirmExpectations.value })
  ElMessage.success(`已写入 ${r.applied} 条用例`)
}
async function suggestScenarios() {
  const r: any = await aiApi.scenarioSuggestion(1)
  scenarioChains.value = r.chains || []
}
async function reviewCategory() {
  if (!selected.value || !analysis.value) return
  await aiApi.review(selected.value, { category: analysis.value.category, reviewed: true, parameter_usages: analysis.value.parameter_usages || [] })
  ElMessage.success('AI 分类与参数用途已经人工确认并写入资产')
}
onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">AI 测试助手</h1><div class="page-desc">独立扩展模块：默认离线引擎，AI 产出均为建议，必须人工审核后写入正式资产</div></div>
      <el-tag :type="statusInfo.enabled ? 'success' : 'info'">{{ statusInfo.enabled ? statusInfo.provider : '离线启发式引擎' }}</el-tag>
    </div>

    <div class="panel">
      <div class="toolbar">
        <el-select v-model="selected" placeholder="选择接口资产" filterable style="width:420px">
          <el-option v-for="e in endpoints" :key="e.id" :label="`${e.method} ${e.path_template}`" :value="e.id" />
        </el-select>
        <el-button type="primary" @click="analyze">分析接口</el-button>
        <el-button @click="loadCandidates">生成用例候选</el-button>
        <el-button @click="suggestScenarios">推测业务链路</el-button>
      </div>
      <el-alert type="warning" :closable="false" title="人工审核要求：AI 不得未经确认直接修改正式断言；自动生成的预期结果一律标记「待确认」。" />
    </div>

    <el-tabs v-model="activeTab" class="mt-16">
      <el-tab-pane label="接口分析" name="analyze">
        <el-card shadow="never" v-if="analysis">
          <el-descriptions :column="2" border size="small">
            <el-descriptions-item label="推断分类">{{ analysis.category }}</el-descriptions-item>
            <el-descriptions-item label="置信度">{{ analysis.confidence }}</el-descriptions-item>
            <el-descriptions-item label="摘要" :span="2">{{ analysis.summary }}</el-descriptions-item>
          </el-descriptions>
          <h4>参数用途（推断）</h4>
          <el-table :data="analysis.parameter_usages || []" size="small">
            <el-table-column prop="name" label="参数" width="200" />
            <el-table-column prop="usage" label="用途推断" />
            <el-table-column label="是否推断" width="100"><template #default="{ row }"><el-tag size="small" :type="row.inferred ? 'warning' : 'info'">{{ row.inferred ? '推断' : '待确认' }}</el-tag></template></el-table-column>
          </el-table>
          <h4>测试点建议</h4>
          <ul><li v-for="(p, i) in analysis.test_points || []" :key="i">{{ p }}</li></ul>
          <el-button v-if="user.can('editor')" type="primary" size="small" @click="reviewCategory">人工确认并写入资产</el-button>
        </el-card>
        <el-empty v-else description="请选择接口并点击「分析接口」" />
      </el-tab-pane>

      <el-tab-pane label="用例候选" name="cases">
        <el-card shadow="never" v-if="candidates.length">
          <el-table :data="candidates" size="small" @selection-change="(rows: any[]) => checked = rows.map(r => r.name)">
            <el-table-column type="selection" width="45" />
            <el-table-column prop="name" label="候选用例" min-width="280" />
            <el-table-column prop="case_type" label="类型" width="160" />
            <el-table-column prop="design_method" label="设计方法论" width="130">
              <template #default="{ row }">
                <el-tag size="small" type="info" effect="plain">{{ row.design_method || row.request_config?._design?.method_name || '—' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="priority" label="优先级" width="100" />
            <el-table-column label="预期" width="110"><el-tag size="small" type="warning">待确认</el-tag></el-table-column>
          </el-table>
          <div class="muted mt-8" style="font-size:12px">
            用例依据等价类划分、边界值、判定表、状态转换、场景法、幂等性、契约、鲁棒性、安全、性能等业界通用测试设计方法生成；预期结果均需人工确认。
          </div>
          <div class="toolbar mt-16">
            <el-checkbox v-model="confirmExpectations">我已确认这些用例的预期结果（否则保持待确认）</el-checkbox>
            <el-button v-if="user.can('editor')" type="primary" @click="apply">写入已勾选用例</el-button>
          </div>
        </el-card>
        <el-empty v-else description="点击「生成用例候选」" />
      </el-tab-pane>

      <el-tab-pane label="业务链路" name="chains">
        <el-card shadow="never">
          <div v-for="(chain, i) in scenarioChains" :key="i" class="chain">
            <strong>{{ chain.name }}</strong>
            <div v-for="(step, j) in chain.steps" :key="j" class="chain-step">
              {{ j + 1 }}. {{ step.method }} {{ step.path }} <span class="muted">（命中 {{ step.hits }}）</span>
            </div>
          </div>
          <el-empty v-if="!scenarioChains.length" description="点击「推测业务链路」" />
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<style scoped>
h4 { margin: 16px 0 8px; }
.chain { padding: 12px 0; border-bottom: 1px solid var(--border); }
.chain-step { padding: 4px 0 4px 18px; font-family: Menlo, Consolas, monospace; font-size: 12px; }
</style>
