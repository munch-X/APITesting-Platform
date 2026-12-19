<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { appApi, debugApi, endpointApi, envApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const endpoints = ref<any[]>([])
const filtered = computed(() => {
  const k = keyword.value.trim().toLowerCase()
  if (!k) return endpoints.value
  return endpoints.value.filter((e) =>
    [e.name, e.method, e.path_template, e.host].some((v) => String(v || '').toLowerCase().includes(k)),
  )
})
const keyword = ref('')
const selectedId = ref<number | null>(null)
const template = ref<any>(null)
const environments = ref<any[]>([])
const clientProfiles = ref<any[]>([])
const response = ref<any>(null)
const loading = ref(false)
const listLoading = ref(false)
const activeTab = ref('response')
const history = ref<any[]>([])
const varsText = ref('{}')
const record = ref(false)
const savingCase = ref(false)

const request = reactive<any>({
  method: 'GET', url: '', environment_id: null, client_type: '',
  headers: [{ key: 'Content-Type', value: 'application/json', enabled: true }],
  query: [{ key: '', value: '', enabled: true }],
  body_type: 'none', body: '{\n  \n}', timeout: 15, verify_ssl: true,
})

async function load() {
  listLoading.value = true
  try {
    const [eps, envs, hist, profiles] = await Promise.all([
      debugApi.endpoints({}), envApi.list({ page: 1, page_size: 200 }),
      debugApi.history({ page: 1, page_size: 20 }), appApi.clientProfiles(),
    ]) as any[]
    endpoints.value = eps || []
    environments.value = envs.items
    history.value = hist.items
    clientProfiles.value = profiles.profiles || []
  } finally { listLoading.value = false }
}

function toMap(items: any[]) {
  const result: Record<string, string> = {}
  for (const item of items) if (item.enabled && item.key) result[item.key] = item.value
  return result
}
function addRow(target: 'headers' | 'query') { request[target].push({ key: '', value: '', enabled: true }) }

async function select(row: any) {
  selectedId.value = row.id
  template.value = await debugApi.template(row.id)
  const t = template.value
  request.method = t.method
  request.url = t.url
  request.headers = t.headers?.length ? t.headers : [{ key: '', value: '', enabled: true }]
  request.query = t.query?.length ? t.query : [{ key: '', value: '', enabled: true }]
  request.body_type = t.body_type || 'none'
  request.body = t.body || '{\n  \n}'
  response.value = null
}

async function send() {
  if (!request.url) { ElMessage.warning('请选择左侧已录制的接口或输入请求 URL'); return }
  let variables: Record<string, string> = {}
  try { variables = JSON.parse(varsText.value || '{}') } catch { ElMessage.error('运行变量不是合法 JSON'); return }
  loading.value = true
  try {
    let body: any = null
    if (request.body_type === 'json') {
      try { body = JSON.parse(request.body) } catch { ElMessage.error('JSON 请求体格式错误'); return }
    } else body = request.body
    response.value = await debugApi.send({
      method: request.method, url: request.url,
      environment_id: request.environment_id || undefined,
      endpoint_id: selectedId.value || undefined,
      flow_id: template.value?.flow_id || undefined,
      headers: toMap(request.headers), query: toMap(request.query),
      body_type: request.body_type, body, variables,
      timeout: Number(request.timeout), verify_ssl: request.verify_ssl,
      record: record.value, client_type: request.client_type || undefined,
    })
    activeTab.value = 'response'
    if (record.value && response.value?.endpoint_id) {
      ElMessage.success(`已录制为接口资产 #${response.value.endpoint_id}`)
      await load()
    }
    const hist: any = await debugApi.history({ page: 1, page_size: 20 })
    history.value = hist.items
  } catch { response.value = null }
  finally { loading.value = false }
}

async function saveAsCase() {
  if (!request.url) { ElMessage.warning('请先选择接口'); return }
  savingCase.value = true
  try {
    await debugApi.send({
      method: request.method, url: request.url,
      endpoint_id: selectedId.value || undefined,
      headers: toMap(request.headers), query: toMap(request.query),
      body_type: request.body_type, body: request.body_type === 'json' ? JSON.parse(request.body || '{}') : request.body,
      save_as_case: true, case_name: `调试·${selected.value?.name || request.url}`,
      variables: JSON.parse(varsText.value || '{}'),
      client_type: request.client_type || undefined,
    })
    ElMessage.success('已保存为测试用例（预期结果待人工确认）')
    await load()
  } catch (e) { /* 拦截器已提示 */ }
  finally { savingCase.value = false }
}

const selected = computed(() => endpoints.value.find((e) => e.id === selectedId.value))
function applyEnv() {
  const env = environments.value.find((e) => e.id === request.environment_id)
  if (env?.base_url && !request.url) request.url = `${env.base_url.replace(/\/$/, '')}/`
}
async function gotoEndpoint() { await endpointApi.detail(selectedId.value || 0) }

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">接口调试</h1><div class="page-desc">从已录制接口资产选择请求模板，可编辑后发送、录制成资产或保存为用例</div></div>
      <el-tag type="info">已录制接口 {{ endpoints.length }}</el-tag>
    </div>

    <el-row :gutter="12">
      <el-col :span="7">
        <div class="panel" style="padding:12px">
          <el-input v-model="keyword" placeholder="搜索方法 / 路径 / 域名" clearable size="small" />
          <div v-loading="listLoading" class="ep-list">
            <div v-for="ep in filtered" :key="ep.id" class="ep-item" :class="{ active: ep.id === selectedId }" @click="select(ep)">
              <div class="ep-top">
                <el-tag size="small" :type="ep.method === 'GET' ? 'success' : ep.method === 'POST' ? 'primary' : 'warning'">{{ ep.method }}</el-tag>
                <span class="ep-path" :title="ep.path_template">{{ ep.path_template }}</span>
              </div>
              <div class="ep-meta">
                <span>{{ ep.host }}</span>
                <span>流量 {{ ep.hit_count }} · 用例 {{ ep.case_count }}</span>
              </div>
              <div class="ep-meta" v-if="ep.latest_status">最近 {{ ep.latest_status }} · {{ ep.latest_duration_ms }}ms</div>
            </div>
            <el-empty v-if="!listLoading && !filtered.length" description="暂无已录制接口" :image-size="60" />
          </div>
        </div>
      </el-col>

      <el-col :span="17">
        <div class="panel">
          <div class="sel-bar" v-if="selected">
            当前接口：<strong>{{ selected.name }}</strong>
            <el-tag size="small" v-if="template?.latest_status">{{ template.latest_status }}</el-tag>
            <el-button link type="primary" size="small" @click="gotoEndpoint">查看资产详情</el-button>
            <span class="hint-inline">{{ template?.hint }}</span>
          </div>
          <div class="hint" v-else>← 请从左侧选择一条已录制接口；系统会自动带出真实请求的 Method / URL / Headers / Query / Body。</div>
          <div style="display:flex;gap:8px;align-items:center;margin-top:10px">
            <el-select v-model="request.method" style="width:120px">
              <el-option v-for="m in ['GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS']" :key="m" :label="m" :value="m" />
            </el-select>
            <el-select v-model="request.environment_id" placeholder="环境（可选）" clearable style="width:180px" @change="applyEnv">
              <el-option v-for="e in environments" :key="e.id" :label="e.name" :value="e.id" />
            </el-select>
            <el-select v-model="request.client_type" placeholder="端型（可选）" clearable style="width:170px">
              <el-option v-for="p in clientProfiles" :key="p.key" :label="p.name" :value="p.key" />
            </el-select>
            <el-input v-model="request.url" placeholder="https://host/path（支持双花括号变量占位）" style="flex:1" />
            <el-button type="primary" :loading="loading" @click="send">发送</el-button>
          </div>
          <div style="display:flex;gap:14px;align-items:center;margin-top:10px;flex-wrap:wrap">
            <el-checkbox v-model="record">同时录制到接口资产</el-checkbox>
            <el-checkbox v-model="request.verify_ssl">校验证书</el-checkbox>
            <span class="muted">超时</span><el-input-number v-model="request.timeout" :min="1" :max="120" size="small" controls-position="right" style="width:110px" />
            <el-button size="small" :loading="savingCase" @click="saveAsCase">保存为用例</el-button>
            <span class="muted">运行变量(JSON)</span>
            <el-input v-model="varsText" size="small" style="width:220px" placeholder='{"token":"xxx"}' />
          </div>

          <el-tabs class="mt-16">
            <el-tab-pane label="Query 参数">
              <div v-for="(item, i) in request.query" :key="i" style="display:flex;gap:8px;margin-bottom:6px">
                <el-checkbox v-model="item.enabled" />
                <el-input v-model="item.key" placeholder="参数名" style="width:220px" />
                <el-input v-model="item.value" placeholder="值（支持变量占位）" style="flex:1" />
              </div>
              <el-button size="small" @click="addRow('query')">添加参数</el-button>
            </el-tab-pane>
            <el-tab-pane label="Headers">
              <div v-for="(item, i) in request.headers" :key="i" style="display:flex;gap:8px;margin-bottom:6px">
                <el-checkbox v-model="item.enabled" />
                <el-input v-model="item.key" placeholder="Header 名" style="width:220px" />
                <el-input v-model="item.value" placeholder="值" style="flex:1" />
              </div>
              <el-button size="small" @click="addRow('headers')">添加 Header</el-button>
            </el-tab-pane>
            <el-tab-pane label="Body">
              <el-select v-model="request.body_type" style="width:160px;margin-bottom:8px">
                <el-option v-for="t in ['none','json','raw','form']" :key="t" :label="t" :value="t" />
              </el-select>
              <el-input v-if="request.body_type === 'json' || request.body_type === 'raw'" v-model="request.body" type="textarea" :rows="8" />
              <div v-else class="hint">{{ request.body_type === 'none' ? '当前请求无 Body' : '表单字段请在 Query/Headers 中配置' }}</div>
            </el-tab-pane>
          </el-tabs>
        </div>

        <el-card shadow="never" class="mt-16" v-if="response">
          <template #header>
            <div style="display:flex;align-items:center;gap:12px">
              <span>响应结果</span>
              <el-tag :type="response.status_code && response.status_code < 400 ? 'success' : 'danger'">{{ response.status_code ?? 'ERROR' }}</el-tag>
              <el-tag type="info">{{ response.duration_ms }} ms</el-tag>
              <el-tag v-if="response.recorded" type="success">已录制</el-tag>
              <span v-if="response.error" style="color:var(--danger)">{{ response.error }}</span>
            </div>
          </template>
          <el-tabs v-model="activeTab">
            <el-tab-pane label="Body" name="response"><pre class="json-view">{{ response.body || '(空)' }}</pre></el-tab-pane>
            <el-tab-pane label="Headers" name="headers"><pre class="json-view">{{ JSON.stringify(response.headers, null, 2) }}</pre></el-tab-pane>
            <el-tab-pane label="实际请求" name="request"><pre class="json-view">{{ JSON.stringify(response.request, null, 2) }}</pre></el-tab-pane>
            <el-tab-pane label="录制响应基线" name="baseline" v-if="template?.response_excerpt">
              <pre class="json-view">{{ template.response_excerpt }}</pre>
            </el-tab-pane>
          </el-tabs>
        </el-card>

        <el-card shadow="never" class="mt-16" header="最近调试历史">
          <el-table :data="history" size="small" empty-text="暂无调试记录">
            <el-table-column prop="actor" label="操作者" width="110" />
            <el-table-column prop="host" label="目标 Host" min-width="160" />
            <el-table-column label="接口" min-width="140"><template #default="{ row }">{{ row.detail?.endpoint_id ? `#${row.detail.endpoint_id}` : '-' }}</template></el-table-column>
            <el-table-column label="状态码" width="90"><template #default="{ row }">{{ row.detail?.status_code ?? '-' }}</template></el-table-column>
            <el-table-column label="耗时" width="90"><template #default="{ row }">{{ row.detail?.duration_ms ?? '-' }} ms</template></el-table-column>
            <el-table-column prop="created_at" label="时间" width="180" :formatter="$fmtCell" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.ep-list { margin-top: 10px; max-height: 720px; overflow: auto; }
.ep-item { padding: 9px 10px; border: 1px solid var(--border); border-radius: 6px; margin-bottom: 8px; cursor: pointer; }
.ep-item:hover { border-color: #93c5fd; }
.ep-item.active { border-color: #3b82f6; background: #eff6ff; }
.ep-top { display: flex; gap: 8px; align-items: center; }
.ep-path { font-size: 12px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ep-meta { display: flex; justify-content: space-between; gap: 8px; margin-top: 5px; font-size: 11px; color: var(--muted); }
.sel-bar { display: flex; align-items: center; gap: 10px; font-size: 13px; flex-wrap: wrap; }
.hint { color: var(--muted); font-size: 13px; padding: 6px 0; }
.hint-inline { color: var(--muted); font-size: 12px; }
.muted { color: var(--muted); font-size: 12px; }
</style>
