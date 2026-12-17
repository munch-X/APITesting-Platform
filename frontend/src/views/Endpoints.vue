<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { endpointApi, caseApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const stats = ref<any>({})
const query = reactive<any>({ page: 1, page_size: 20, project_id: null, method: '', category: '', keyword: '' })
const detail = ref<any>({})
const drawer = ref(false)
const editDialog = ref(false)
const editForm = reactive<any>({ id: null, name: '', category: '', tags: '', owner: '', importance: 'normal', version: '1.0', status: 'active', notes: '' })
const pathDialog = ref(false)
const pathForm = reactive({ id: 0, path_template: '' })

async function load() {
  loading.value = true
  try {
    const [list, st] = await Promise.all([endpointApi.list(query), endpointApi.stats({ project_id: query.project_id })]) as any[]
    rows.value = list.items; total.value = list.total; stats.value = st
  } finally { loading.value = false }
}
async function open(row: any) { detail.value = await endpointApi.detail(row.id); drawer.value = true }
function openEdit(row: any) { Object.assign(editForm, { id: row.id, name: row.name, category: row.category, tags: (row.tags || []).join(','), owner: row.owner, importance: row.importance, version: row.version, status: row.status, notes: row.notes }); editDialog.value = true }
async function save() {
  await endpointApi.update(editForm.id, { ...editForm, tags: editForm.tags.split(',').map((x: string) => x.trim()).filter(Boolean) })
  ElMessage.success('已保存'); editDialog.value = false; load()
}
function openPath(row: any) { pathForm.id = row.id; pathForm.path_template = row.path_template; pathDialog.value = true }
async function savePath() { await endpointApi.reviewPath(pathForm.id, pathForm); ElMessage.success('路径模板已修正'); pathDialog.value = false; load() }
async function confirmParam(param: any) {
  await endpointApi.confirmParam(detail.value.id, param.id, { required: param.required_confirmed ?? param.required_inferred })
  ElMessage.success('参数已确认'); await open({ id: detail.value.id })
}
async function generateCases(row: any) { const r: any = await caseApi.generate(row.id); ElMessage.success(`生成 ${r.created} 条候选用例`) }
async function remove(row: any) { await ElMessageBox.confirm(`删除接口「${row.name}」？原始流量不受影响。`, '警告', { type: 'warning' }); await endpointApi.remove(row.id); load() }
async function exportAll() { const data = await endpointApi.export(); const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'endpoints.json'; a.click() }

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">接口资产</h1><div class="page-desc">接口总数 {{ stats.total ?? 0 }} · 由流量按「项目+方法+Host+规范化Path」指纹去重生成</div></div>
      <div><el-button @click="exportAll">导出 JSON</el-button><el-button @click="load">刷新</el-button></div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-input v-model="query.keyword" placeholder="搜索接口名/路径/指纹" clearable style="width:260px" @keyup.enter="load" />
        <el-select v-model="query.method" placeholder="方法" clearable style="width:100px"><el-option v-for="m in ['GET','POST','PUT','PATCH','DELETE','WS']" :key="m" :label="m" :value="m" /></el-select>
        <el-input v-model="query.category" placeholder="业务分类" clearable style="width:150px" />
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="method" label="方法" width="80"><template #default="{ row }"><el-tag size="small">{{ row.method }}</el-tag></template></el-table-column>
        <el-table-column prop="name" label="接口名称" min-width="200" show-overflow-tooltip />
        <el-table-column prop="host" label="Host" width="180" />
        <el-table-column prop="path_template" label="路径模板" min-width="200" show-overflow-tooltip />
        <el-table-column prop="category" label="分类" width="120" />
        <el-table-column prop="hit_count" label="命中" width="80" />
        <el-table-column label="AI" width="80"><template #default="{ row }"><el-tag v-if="row.ai_reviewed" type="success" size="small">已审</el-tag><el-tag v-else-if="row.ai_category" type="warning" size="small">待审</el-tag></template></el-table-column>
        <el-table-column label="操作" width="220" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="open(row)">详情</el-button>
            <el-button v-if="user.can('editor')" link @click="openEdit(row)">编辑</el-button>
            <el-button v-if="user.can('editor')" link @click="generateCases(row)">生成用例</el-button>
            <el-button v-if="user.can('editor')" link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-drawer v-model="drawer" title="接口资产详情" size="65%">
      <template v-if="detail.id">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="接口">{{ detail.method }} {{ detail.path_template }}</el-descriptions-item>
          <el-descriptions-item label="Host">{{ detail.host }}</el-descriptions-item>
          <el-descriptions-item label="分类">{{ detail.category }}</el-descriptions-item>
          <el-descriptions-item label="负责人">{{ detail.owner || '-' }}</el-descriptions-item>
          <el-descriptions-item label="指纹" :span="2">{{ detail.fingerprint }}</el-descriptions-item>
          <el-descriptions-item label="备注" :span="2">{{ detail.notes }}</el-descriptions-item>
        </el-descriptions>
        <div style="margin-top:12px" v-if="user.can('editor')">
          <el-button size="small" @click="openPath(detail)">人工修正路径模板</el-button>
        </div>
        <el-tabs class="mt-16">
          <el-tab-pane :label="`参数 (${detail.parameters?.length || 0})`">
            <el-table :data="detail.parameters || []" size="small">
              <el-table-column prop="location" label="位置" width="90" />
              <el-table-column prop="name" label="参数名" width="180" />
              <el-table-column prop="data_type" label="类型" width="100" />
              <el-table-column prop="sample_value" label="样本" min-width="140" show-overflow-tooltip />
              <el-table-column label="必填推断" width="100"><template #default="{ row }"><el-tag size="small" :type="row.required_confirmed ? 'success' : 'warning'">{{ row.required_confirmed === true ? '已确认' : row.required_confirmed === false ? '否' : '待确认' }}</el-tag></template></el-table-column>
              <el-table-column label="操作" width="100"><template #default="{ row }"><el-button v-if="user.can('editor')" link type="primary" @click="confirmParam(row)">确认</el-button></template></el-table-column>
            </el-table>
          </el-tab-pane>
          <el-tab-pane :label="`结构快照 (${detail.schemas?.length || 0})`"><pre class="json-view">{{ JSON.stringify(detail.schemas, null, 2) }}</pre></el-tab-pane>
          <el-tab-pane :label="`历史流量 (${detail.recent_flows?.length || 0})`">
            <el-table :data="detail.recent_flows || []" size="small">
              <el-table-column prop="method" label="方法" width="80" />
              <el-table-column prop="url" label="URL" min-width="240" show-overflow-tooltip />
              <el-table-column prop="response_status" label="状态" width="80" />
              <el-table-column prop="duration_ms" label="耗时" width="90" />
            </el-table>
          </el-tab-pane>
        </el-tabs>
      </template>
    </el-drawer>

    <el-dialog v-model="editDialog" title="编辑接口资产" width="600px">
      <el-form :model="editForm" label-width="90px">
        <el-form-item label="名称"><el-input v-model="editForm.name" /></el-form-item>
        <el-form-item label="业务分类"><el-input v-model="editForm.category" /></el-form-item>
        <el-form-item label="标签"><el-input v-model="editForm.tags" placeholder="逗号分隔" /></el-form-item>
        <el-form-item label="负责人"><el-input v-model="editForm.owner" /></el-form-item>
        <el-form-item label="重要等级"><el-select v-model="editForm.importance"><el-option label="high" value="high" /><el-option label="normal" value="normal" /><el-option label="low" value="low" /></el-select></el-form-item>
        <el-form-item label="版本"><el-input v-model="editForm.version" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="editForm.notes" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="editDialog = false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="pathDialog" title="人工修正动态路径模板" width="560px">
      <div class="hint">系统只把数字 / UUID / 长十六进制段标记为动态候选，请人工确认后修正。</div>
      <el-input v-model="pathForm.path_template" />
      <template #footer><el-button @click="pathDialog = false">取消</el-button><el-button type="primary" @click="savePath">保存并校验指纹冲突</el-button></template>
    </el-dialog>
  </div>
</template>

<style scoped>
.hint { color: var(--muted); font-size: 13px; margin-bottom: 10px; }
</style>
