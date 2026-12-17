<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { envApi, projectApi, appApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const projects = ref<any[]>([])
const applications = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ page: 1, page_size: 20, project_id: null as number | null, keyword: '' })
const dialog = ref(false)
const editing = ref<number | null>(null)
const form = reactive<any>({ project_id: null, name: '', base_url: '', description: '', is_default: false, variables: {} })
const variables = ref<any[]>([])
const varDialog = ref(false)
const varForm = reactive<any>({ scope: 'global', ref_id: 0, name: '', value: '', is_secret: false, description: '' })
const appForm = reactive<any>({ project_id: null, name: '', app_type: 'web', package_name: '', description: '' })
const appDialog = ref(false)

const projectNames = computed<Record<number, string>>(() => {
  const map: Record<number, string> = {}
  for (const p of projects.value) map[p.id] = p.name
  return map
})
const shownApps = computed(() =>
  query.project_id ? applications.value.filter((a) => a.project_id === query.project_id) : applications.value,
)

async function load() {
  loading.value = true
  try {
    const [envs, projs, apps] = await Promise.all([
      envApi.list(query), projectApi.list({ page: 1, page_size: 200 }), appApi.list({ page: 1, page_size: 200 }),
    ]) as any[]
    rows.value = envs.items; total.value = envs.total
    projects.value = projs.items; applications.value = apps.items
  } finally { loading.value = false }
}
async function loadVariables() { variables.value = (await envApi.variables({ scope: 'global' })) as any[] }

function openCreate() { editing.value = null; Object.assign(form, { project_id: query.project_id, name: '', base_url: '', description: '', is_default: false, variables: {}, variablesText: '{}' }); dialog.value = true }
function openEdit(row: any) { editing.value = row.id; Object.assign(form, { project_id: row.project_id, name: row.name, base_url: row.base_url, description: row.description, is_default: row.is_default, variables: row.variables || {}, variablesText: JSON.stringify(row.variables || {}, null, 2) }); dialog.value = true }
async function save() {
  try { form.variables = JSON.parse(form.variablesText || '{}') }
  catch { ElMessage.error('变量不是合法 JSON'); return }
  const payload = { project_id: form.project_id, name: form.name, base_url: form.base_url, description: form.description, is_default: form.is_default, variables: form.variables }
  if (editing.value) await envApi.update(editing.value, payload)
  else await envApi.create(payload)
  ElMessage.success('已保存'); dialog.value = false; load()
}
async function remove(row: any) { await ElMessageBox.confirm(`确认删除环境「${row.name}」？`, '警告', { type: 'warning' }); await envApi.remove(row.id); ElMessage.success('已删除'); load() }
async function saveVariable() { await envApi.upsertVariable(varForm); ElMessage.success('变量已保存'); varDialog.value = false; loadVariables() }
async function removeVariable(row: any) { await envApi.removeVariable(row.id); loadVariables() }
async function saveApp() { await appApi.create(appForm); ElMessage.success('应用端已创建'); appDialog.value = false; load() }
async function removeApp(row: any) { await ElMessageBox.confirm(`删除应用端「${row.name}」？`, '警告', { type: 'warning' }); await appApi.remove(row.id); load() }

onMounted(() => { load(); loadVariables() })
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">环境管理</h1><div class="page-desc">环境地址、变量与应用端（Web / Android / iOS / 小程序 / H5）</div></div>
      <div>
        <el-button @click="varDialog = true">全局变量</el-button>
        <el-button @click="appDialog = true">新增应用端</el-button>
        <el-button v-if="user.can('editor')" type="primary" @click="openCreate">新建环境</el-button>
      </div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-select v-model="query.project_id" placeholder="全部项目" clearable style="width:200px" @change="load">
          <el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" />
        </el-select>
        <el-input v-model="query.keyword" placeholder="搜索环境" clearable style="width:220px" @keyup.enter="load" />
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="name" label="环境名称" width="160" />
        <el-table-column prop="base_url" label="Base URL" min-width="220" />
        <el-table-column label="默认" width="80"><template #default="{ row }"><el-tag v-if="row.is_default" type="success" size="small">默认</el-tag></template></el-table-column>
        <el-table-column label="变量数" width="90"><template #default="{ row }">{{ Object.keys(row.variables || {}).length }}</template></el-table-column>
        <el-table-column prop="description" label="说明" min-width="150" />
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button v-if="user.can('editor')" link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="user.can('editor')" link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-card shadow="never" class="mt-16">
      <template #header>
        <div style="display:flex;align-items:center;gap:12px">
          <span>应用端列表</span>
          <el-tag size="small" type="info">共 {{ shownApps.length }} 个</el-tag>
          <span style="font-size:12px;color:var(--muted)">按上方「全部项目」筛选；每个应用端标明所属项目，避免同名混淆</span>
        </div>
      </template>
      <el-table :data="shownApps" size="small" empty-text="暂无应用端">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column label="所属项目" min-width="150"><template #default="{ row }">{{ projectNames[row.project_id] || `项目 #${row.project_id}` }}</template></el-table-column>
        <el-table-column prop="name" label="名称" min-width="120" />
        <el-table-column prop="app_type" label="类型" width="120" />
        <el-table-column prop="package_name" label="包名" min-width="140" />
        <el-table-column label="操作" width="80"><template #default="{ row }"><el-button v-if="user.can('editor')" link type="danger" @click="removeApp(row)">删除</el-button></template></el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialog" :title="editing ? '编辑环境' : '新建环境'" width="560px">
      <el-form :model="form" label-width="95px">
        <el-form-item label="所属项目"><el-select v-model="form.project_id" style="width:100%"><el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" /></el-select></el-form-item>
        <el-form-item label="环境名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="Base URL"><el-input v-model="form.base_url" placeholder="https://api.example.com" /></el-form-item>
        <el-form-item label="设为默认"><el-switch v-model="form.is_default" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="form.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="变量(JSON)"><el-input v-model="form.variablesText" type="textarea" :rows="4" placeholder='{"token":"xxx"}' /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="varDialog" title="全局变量" width="760px">
      <el-table :data="variables" size="small">
        <el-table-column prop="name" label="变量名" /><el-table-column prop="value" label="值" />
        <el-table-column label="敏感" width="80"><template #default="{ row }"><el-tag v-if="row.is_secret" type="warning" size="small">是</el-tag></template></el-table-column>
        <el-table-column label="操作" width="80"><template #default="{ row }"><el-button link type="danger" @click="removeVariable(row)">删除</el-button></template></el-table-column>
      </el-table>
      <div class="mt-16" style="display:flex;gap:8px">
        <el-input v-model="varForm.name" placeholder="变量名" style="width:150px" />
        <el-input v-model="varForm.value" placeholder="值" style="width:200px" />
        <el-checkbox v-model="varForm.is_secret">敏感</el-checkbox>
        <el-button type="primary" @click="saveVariable">添加</el-button>
      </div>
    </el-dialog>

    <el-dialog v-model="appDialog" title="新增应用端" width="520px">
      <el-form :model="appForm" label-width="90px">
        <el-form-item label="项目"><el-select v-model="appForm.project_id" style="width:100%"><el-option v-for="p in projects" :key="p.id" :label="p.name" :value="p.id" /></el-select></el-form-item>
        <el-form-item label="名称"><el-input v-model="appForm.name" /></el-form-item>
        <el-form-item label="类型"><el-select v-model="appForm.app_type"><el-option v-for="t in ['web','android','ios','miniapp','h5','other']" :key="t" :label="t" :value="t" /></el-select></el-form-item>
        <el-form-item label="包名"><el-input v-model="appForm.package_name" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="appDialog = false">取消</el-button><el-button type="primary" @click="saveApp">保存</el-button></template>
    </el-dialog>
  </div>
</template>
