<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { scenarioApi, endpointApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const endpoints = ref<any[]>([])
const total = ref(0)
const query = reactive<any>({ page: 1, page_size: 20, keyword: '' })
const dialog = ref(false)
const editing = ref<number | null>(null)
const form = reactive<any>({ name: '', description: '', status: 'draft' })
const detail = ref<any>({})
const drawer = ref(false)
const stepDialog = ref(false)
const editingStep = ref<number | null>(null)
const stepForm = reactive<any>({ endpoint_id: null, order_no: 1, name: '', request_config_text: '{}', extract_config_text: '{}', assert_config_text: '[]' })

async function load() {
  const [list, eps] = await Promise.all([scenarioApi.list(query), endpointApi.list({ page: 1, page_size: 300 })]) as any[]
  rows.value = list.items; total.value = list.total; endpoints.value = eps.items
}
function openCreate() { editing.value = null; Object.assign(form, { name: '', description: '', status: 'draft' }); dialog.value = true }
function openEdit(row: any) { editing.value = row.id; Object.assign(form, { name: row.name, description: row.description, status: row.status }); dialog.value = true }
async function save() {
  if (editing.value) await scenarioApi.update(editing.value, form)
  else await scenarioApi.create(form)
  ElMessage.success('已保存'); dialog.value = false; load()
}
async function remove(row: any) { await ElMessageBox.confirm(`删除场景「${row.name}」？`, '警告', { type: 'warning' }); await scenarioApi.remove(row.id); load() }
async function open(id: number) { detail.value = await scenarioApi.detail(id); drawer.value = true }
function openStep(step?: any) {
  editingStep.value = step?.id || null
  Object.assign(stepForm, {
    endpoint_id: step?.endpoint_id || null, order_no: step?.order_no || (detail.value.steps?.length || 0) + 1,
    name: step?.name || '',
    request_config_text: JSON.stringify(step?.request_config || {}, null, 2),
    extract_config_text: JSON.stringify(step?.extract_config || {}, null, 2),
    assert_config_text: JSON.stringify(step?.assert_config || [], null, 2),
  })
  stepDialog.value = true
}
async function saveStep() {
  let request_config: any, extract_config: any, assert_config: any
  try {
    request_config = JSON.parse(stepForm.request_config_text)
    extract_config = JSON.parse(stepForm.extract_config_text)
    assert_config = JSON.parse(stepForm.assert_config_text)
  } catch { ElMessage.error('JSON 格式错误'); return }
  const payload = { endpoint_id: stepForm.endpoint_id, order_no: Number(stepForm.order_no), name: stepForm.name, request_config, extract_config, assert_config }
  if (editingStep.value) await scenarioApi.updateStep(detail.value.id, editingStep.value, payload)
  else await scenarioApi.addStep(detail.value.id, payload)
  ElMessage.success('步骤已保存'); stepDialog.value = false; await open(detail.value.id); load()
}
async function removeStep(step: any) { await scenarioApi.removeStep(detail.value.id, step.id); await open(detail.value.id); load() }

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">业务场景</h1><div class="page-desc">多步骤编排，支持步骤间参数提取与关联，按依赖顺序执行</div></div>
      <el-button v-if="user.can('editor')" type="primary" @click="openCreate">新建场景</el-button>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-input v-model="query.keyword" placeholder="搜索场景" clearable style="width:240px" @keyup.enter="load" />
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" size="small">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="name" label="场景名称" min-width="200" />
        <el-table-column prop="step_count" label="步骤数" width="100" />
        <el-table-column prop="status" label="状态" width="100" />
        <el-table-column label="AI" width="90"><template #default="{ row }"><el-tag size="small" :type="row.ai_reviewed ? 'success' : 'info'">{{ row.ai_generated ? (row.ai_reviewed ? '已审' : '待审') : '手动' }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="open(row.id)">步骤编排</el-button>
            <el-button v-if="user.can('editor')" link @click="openEdit(row)">编辑</el-button>
            <el-button v-if="user.can('editor')" link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-drawer v-model="drawer" :title="`场景步骤 - ${detail.name}`" size="65%">
      <el-button v-if="user.can('editor')" type="primary" size="small" @click="openStep()">新增步骤</el-button>
      <el-table :data="detail.steps || []" size="small" class="mt-12">
        <el-table-column prop="order_no" label="顺序" width="70" />
        <el-table-column prop="name" label="步骤名称" min-width="180" />
        <el-table-column label="接口" min-width="220"><template #default="{ row }"><span>{{ endpoints.find(e => e.id === row.endpoint_id)?.path_template || '自定义请求' }}</span></template></el-table-column>
        <el-table-column label="提取变量" width="120"><template #default="{ row }">{{ Object.keys(row.extract_config || {}).length }}</template></el-table-column>
        <el-table-column label="断言" width="80"><template #default="{ row }">{{ (row.assert_config || []).length }}</template></el-table-column>
        <el-table-column label="操作" width="130"><template #default="{ row }"><el-button v-if="user.can('editor')" link type="primary" @click="openStep(row)">编辑</el-button><el-button v-if="user.can('editor')" link type="danger" @click="removeStep(row)">删除</el-button></template></el-table-column>
      </el-table>
      <div class="hint mt-16">变量提取：在 request_config 中配置 <code>extract</code> 列表（包含 name / source / path），后续步骤用双花括号包裹变量名即可引用。</div>
    </el-drawer>

    <el-dialog v-model="dialog" :title="editing ? '编辑场景' : '新建场景'" width="520px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="form.description" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="状态"><el-select v-model="form.status"><el-option label="draft" value="draft" /><el-option label="active" value="active" /></el-select></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="stepDialog" :title="editingStep ? '编辑步骤' : '新增步骤'" width="720px">
      <el-form :model="stepForm" label-width="110px">
        <el-form-item label="步骤名称"><el-input v-model="stepForm.name" /></el-form-item>
        <el-row :gutter="12">
          <el-col :span="14"><el-form-item label="关联接口"><el-select v-model="stepForm.endpoint_id" clearable filterable style="width:100%"><el-option v-for="e in endpoints" :key="e.id" :label="`${e.method} ${e.path_template}`" :value="e.id" /></el-select></el-form-item></el-col>
          <el-col :span="10"><el-form-item label="顺序"><el-input-number v-model="stepForm.order_no" :min="1" style="width:100%" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="请求配置"><el-input v-model="stepForm.request_config_text" type="textarea" :rows="7" /></el-form-item>
        <el-form-item label="提取配置"><el-input v-model="stepForm.extract_config_text" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="断言规则"><el-input v-model="stepForm.assert_config_text" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="stepDialog = false">取消</el-button><el-button type="primary" @click="saveStep">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<style scoped>
.hint { color: var(--muted); font-size: 13px; }
</style>
