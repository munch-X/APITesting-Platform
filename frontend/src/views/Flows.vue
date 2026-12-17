<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { flowApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const stats = ref<any>({})
const query = reactive<any>({ page: 1, page_size: 20, project_id: null, session_id: null, endpoint_id: null, method: '', response_status: null, keyword: '' })
const detail = ref<any>({})
const drawer = ref(false)

async function load() {
  loading.value = true
  try {
    const [list, st] = await Promise.all([flowApi.list(query), flowApi.stats({ project_id: query.project_id })]) as any[]
    rows.value = list.items; total.value = list.total; stats.value = st
  } finally { loading.value = false }
}
async function open(row: any) { detail.value = await flowApi.detail(row.id); drawer.value = true }
async function reparse(row: any) { const r: any = await flowApi.reparse(row.id); ElMessage.success(`新增结构快照 ${r.schemas_created}`) }
async function remove(row: any) { await ElMessageBox.confirm('确认删除该原始流量？', '警告', { type: 'warning' }); await flowApi.remove(row.id); load() }

function statusType(code: number) { return code >= 500 ? 'danger' : code >= 400 ? 'warning' : 'success' }
onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">流量管理</h1><div class="page-desc">原始请求响应：总数 {{ stats.total ?? 0 }}，异常 {{ stats.errors ?? 0 }}，平均耗时 {{ stats.avg_duration_ms ?? 0 }} ms</div></div>
      <el-button @click="load">刷新</el-button>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-input v-model="query.keyword" placeholder="搜索 URL/Host/Path" clearable style="width:240px" @keyup.enter="load" />
        <el-select v-model="query.method" placeholder="方法" clearable style="width:100px"><el-option v-for="m in ['GET','POST','PUT','PATCH','DELETE']" :key="m" :label="m" :value="m" /></el-select>
        <el-input-number v-model="query.response_status" placeholder="状态码" :min="100" :max="599" controls-position="right" style="width:140px" />
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="method" label="方法" width="85"><template #default="{ row }"><el-tag size="small">{{ row.method }}</el-tag></template></el-table-column>
        <el-table-column prop="host" label="Host" width="180" />
        <el-table-column prop="path" label="Path" min-width="220" show-overflow-tooltip />
        <el-table-column label="状态" width="90"><template #default="{ row }"><el-tag v-if="row.response_status" :type="statusType(row.response_status)" size="small">{{ row.response_status }}</el-tag><el-tag v-else type="info" size="small">-</el-tag></template></el-table-column>
        <el-table-column prop="duration_ms" label="耗时" width="90"><template #default="{ row }">{{ row.duration_ms }} ms</template></el-table-column>
        <el-table-column prop="started_at" label="采集时间" width="180" :formatter="$fmtCell" />
        <el-table-column label="操作" width="110" fixed="right" align="center">
          <template #default="{ row }">
            <el-tooltip content="详情" placement="top" :show-after="200">
              <el-button link type="primary" class="op-btn" aria-label="详情" @click="open(row)"><el-icon><View /></el-icon></el-button>
            </el-tooltip>
            <el-tooltip v-if="user.can('editor')" content="重解析" placement="top" :show-after="200">
              <el-button link class="op-btn" aria-label="重解析" @click="reparse(row)"><el-icon><Refresh /></el-icon></el-button>
            </el-tooltip>
            <el-tooltip v-if="user.can('editor')" content="删除" placement="top" :show-after="200">
              <el-button link type="danger" class="op-btn" aria-label="删除" @click="remove(row)"><el-icon><Delete /></el-icon></el-button>
            </el-tooltip>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-drawer v-model="drawer" title="流量详情" size="60%">
      <template v-if="detail.id">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="方法">{{ detail.method }}</el-descriptions-item>
          <el-descriptions-item label="状态码">{{ detail.response_status }}</el-descriptions-item>
          <el-descriptions-item label="URL" :span="2">{{ detail.url }}</el-descriptions-item>
          <el-descriptions-item label="内容类型">{{ detail.content_type }}</el-descriptions-item>
          <el-descriptions-item label="耗时">{{ detail.duration_ms }} ms</el-descriptions-item>
          <el-descriptions-item label="开始时间">{{ $fmt(detail.started_at) }}</el-descriptions-item>
          <el-descriptions-item label="结束时间">{{ $fmt(detail.finished_at) }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.error_message" label="错误" :span="2">{{ detail.error_message }}</el-descriptions-item>
        </el-descriptions>
        <el-tabs class="mt-16">
          <el-tab-pane label="请求头"><pre class="json-view">{{ JSON.stringify(detail.request_headers, null, 2) }}</pre></el-tab-pane>
          <el-tab-pane label="请求体"><pre class="json-view">{{ detail.request_body || '(空)' }}</pre></el-tab-pane>
          <el-tab-pane label="响应头"><pre class="json-view">{{ JSON.stringify(detail.response_headers, null, 2) }}</pre></el-tab-pane>
          <el-tab-pane label="响应体"><pre class="json-view">{{ detail.response_body || '(空)' }}</pre></el-tab-pane>
          <el-tab-pane label="结构快照"><pre class="json-view">{{ JSON.stringify(detail.schemas, null, 2) }}</pre></el-tab-pane>
        </el-tabs>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.op-btn { margin: 0 3px; padding: 4px; font-size: 15px; }
.op-btn .el-icon { font-size: 15px; }
</style>
