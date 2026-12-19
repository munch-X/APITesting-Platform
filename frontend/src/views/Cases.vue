<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { appApi, caseApi, endpointApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const endpoints = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const stats = ref<any>({})
const query = reactive<any>({ page: 1, page_size: 20, project_id: null, endpoint_id: null, case_type: '', priority: '', expected_confirmed: null, keyword: '' })
const dialog = ref(false)
const editing = ref<number | null>(null)
const form = reactive<any>({ name: '', endpoint_id: null, method: 'GET', path: '', request_config_text: '{}', assertions_text: '[]', expected_response: '', priority: 'P2', case_type: 'normal', enabled: true })
const genDialog = ref(false)
const genEndpoint = ref<number | null>(null)
const genClientType = ref('')
const clientProfiles = ref<any[]>([])

async function load() {
  loading.value = true
  try {
    const [list, st, eps, profiles] = await Promise.all([
      caseApi.list(query), caseApi.stats({ project_id: query.project_id }),
      endpointApi.list({ page: 1, page_size: 300 }), appApi.clientProfiles(),
    ]) as any[]
    rows.value = list.items; total.value = list.total; stats.value = st; endpoints.value = eps.items
    clientProfiles.value = profiles.profiles || []
  } finally { loading.value = false }
}
function openCreate() {
  editing.value = null
  Object.assign(form, { name: '', endpoint_id: null, method: 'GET', path: '', request_config_text: '{\n  "method": "GET",\n  "host": "",\n  "path": "/",\n  "query": {},\n  "headers": {},\n  "body_type": "none"\n}', assertions_text: '[\n  {"type": "status_code", "op": "eq", "expected": 200}\n]', expected_response: '', priority: 'P2', case_type: 'normal', enabled: true })
  dialog.value = true
}
function openEdit(row: any) {
  editing.value = row.id
  Object.assign(form, {
    name: row.name, endpoint_id: row.endpoint_id, method: row.method, path: row.path,
    request_config_text: JSON.stringify(row.request_config, null, 2),
    assertions_text: JSON.stringify(row.assertions, null, 2),
    expected_response: row.expected_response, priority: row.priority, case_type: row.case_type, enabled: row.enabled,
  })
  dialog.value = true
}
async function save() {
  let request_config: any, assertions: any
  try { request_config = JSON.parse(form.request_config_text); assertions = JSON.parse(form.assertions_text) }
  catch { ElMessage.error('配置 JSON 格式错误'); return }
  const payload = { name: form.name, endpoint_id: form.endpoint_id, method: form.method, path: form.path, request_config, assertions, expected_response: form.expected_response, priority: form.priority, case_type: form.case_type, enabled: form.enabled }
  if (editing.value) await caseApi.update(editing.value, payload)
  else await caseApi.create(payload)
  ElMessage.success('已保存'); dialog.value = false; load()
}
async function generate() {
  if (!genEndpoint.value) { ElMessage.warning('请选择接口'); return }
  const r: any = await caseApi.generate(genEndpoint.value, genClientType.value || undefined)
  ElMessage.success(`生成 ${r.created} 条候选用例（预期结果需人工确认）`)
  genDialog.value = false; load()
}
async function toggle(row: any) { await caseApi.toggle(row.id); load() }
async function confirm(row: any) { await caseApi.confirm(row.id); ElMessage.success('预期已确认'); load() }
async function remove(row: any) { await ElMessageBox.confirm(`删除用例「${row.name}」？`, '警告', { type: 'warning' }); await caseApi.remove(row.id); load() }

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">测试用例</h1><div class="page-desc">总数 {{ stats.total ?? 0 }} · 启用 {{ stats.enabled ?? 0 }} · 预期待确认 {{ stats.unconfirmed ?? 0 }}</div></div>
      <div>
        <el-button v-if="user.can('editor')" @click="genDialog = true">从接口生成</el-button>
        <el-button v-if="user.can('editor')" type="primary" @click="openCreate">新建用例</el-button>
      </div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-input v-model="query.keyword" placeholder="搜索编号/名称" clearable style="width:220px" @keyup.enter="load" />
        <el-select v-model="query.endpoint_id" placeholder="所属接口" clearable filterable style="width:240px" @change="load">
          <el-option v-for="e in endpoints" :key="e.id" :label="`${e.method} ${e.path_template}`" :value="e.id" />
        </el-select>
        <el-select v-model="query.case_type" placeholder="用例类型" clearable style="width:150px" @change="load">
          <el-option v-for="t in ['normal','missing_required','wrong_type','boundary','empty_value','special_chars','permission','token_invalid','response_structure']" :key="t" :label="t" :value="t" />
        </el-select>
        <el-select v-model="query.priority" placeholder="优先级" clearable style="width:110px" @change="load">
          <el-option v-for="p in ['P0','P1','P2','P3']" :key="p" :label="p" :value="p" />
        </el-select>
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" size="small">
        <el-table-column prop="case_no" label="编号" width="160" />
        <el-table-column prop="name" label="用例名称" min-width="220" show-overflow-tooltip />
        <el-table-column prop="case_type" label="类型" width="150" />
        <el-table-column prop="priority" label="优先级" width="90" />
        <el-table-column label="预期" width="110"><template #default="{ row }"><el-tag size="small" :type="row.expected_confirmed ? 'success' : 'warning'">{{ row.expected_confirmed ? '已确认' : '待确认' }}</el-tag></template></el-table-column>
        <el-table-column label="来源" width="100"><template #default="{ row }"><el-tag size="small" :type="row.source === 'ai' ? 'primary' : 'info'">{{ row.source }}</el-tag></template></el-table-column>
        <el-table-column label="启用" width="80"><template #default="{ row }"><el-switch v-model="row.enabled" :disabled="!user.can('editor')" @change="toggle(row)" /></template></el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">{{ user.can('editor') ? '编辑' : '查看' }}</el-button>
            <el-button v-if="user.can('editor') && !row.expected_confirmed" link @click="confirm(row)">确认预期</el-button>
            <el-button v-if="user.can('editor')" link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-dialog v-model="dialog" :title="editing ? '编辑用例' : '新建用例'" width="760px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="用例名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="所属接口"><el-select v-model="form.endpoint_id" clearable filterable style="width:100%"><el-option v-for="e in endpoints" :key="e.id" :label="`${e.method} ${e.path_template}`" :value="e.id" /></el-select></el-form-item>
        <el-row :gutter="12">
          <el-col :span="8"><el-form-item label="方法"><el-input v-model="form.method" /></el-form-item></el-col>
          <el-col :span="16"><el-form-item label="路径"><el-input v-model="form.path" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="请求配置"><el-input v-model="form.request_config_text" type="textarea" :rows="8" /></el-form-item>
        <el-form-item label="断言规则"><el-input v-model="form.assertions_text" type="textarea" :rows="5" /></el-form-item>
        <el-form-item label="预期响应"><el-input v-model="form.expected_response" /></el-form-item>
        <el-row :gutter="12">
          <el-col :span="8"><el-form-item label="优先级"><el-select v-model="form.priority"><el-option v-for="p in ['P0','P1','P2','P3']" :key="p" :label="p" :value="p" /></el-select></el-form-item></el-col>
          <el-col :span="8"><el-form-item label="类型"><el-input v-model="form.case_type" /></el-form-item></el-col>
          <el-col :span="8"><el-form-item label="启用"><el-switch v-model="form.enabled" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button v-if="user.can('editor')" type="primary" @click="save">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="genDialog" title="从接口资产生成候选用例" width="520px">
      <div class="hint">按等价类、边界值、判定表、状态转换、场景、幂等、契约、鲁棒、安全、性能 10 类方法论生成最多 36 类候选用例，其中等价类 10 类、边界值 12 类（经典七点取点、长度 255/256、分页与多字节字符边界）；所有预期结果默认标记「待确认」，边界取点需人工核对业务上下界。</div>
      <el-select v-model="genEndpoint" placeholder="选择接口" filterable style="width:100%">
        <el-option v-for="e in endpoints" :key="e.id" :label="`${e.method} ${e.path_template}`" :value="e.id" />
      </el-select>
      <el-select v-model="genClientType" placeholder="目标端型（可选，注入该端默认请求头）" clearable style="width:100%;margin-top:12px">
        <el-option v-for="p in clientProfiles" :key="p.key" :label="p.name" :value="p.key" />
      </el-select>
      <div class="hint" style="margin-top:8px">选择 Android / iOS / 小程序等端型后，生成的用例会带上对应 User-Agent 与端标识头，便于按端执行与回归。</div>
      <template #footer><el-button @click="genDialog = false">取消</el-button><el-button type="primary" @click="generate">生成</el-button></template>
    </el-dialog>
  </div>
</template>

<style scoped>
.hint { color: var(--muted); font-size: 13px; margin-bottom: 10px; }
</style>
