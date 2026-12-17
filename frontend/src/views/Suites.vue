<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { suiteApi, caseApi, envApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const cases = ref<any[]>([])
const envs = ref<any[]>([])
const total = ref(0)
const query = reactive<any>({ page: 1, page_size: 20, keyword: '' })
const dialog = ref(false)
const editing = ref<number | null>(null)
const form = reactive<any>({ name: '', description: '', environment_id: null, case_ids: [], enabled: true })
const detail = ref<any>({})
const drawer = ref(false)

async function load() {
  const [list, cs, es] = await Promise.all([
    suiteApi.list(query), caseApi.list({ page: 1, page_size: 500 }), envApi.list({ page: 1, page_size: 200 }),
  ]) as any[]
  rows.value = list.items; total.value = list.total; cases.value = cs.items; envs.value = es.items
}
function openCreate() { editing.value = null; Object.assign(form, { name: '', description: '', environment_id: null, case_ids: [], enabled: true }); dialog.value = true }
function openEdit(row: any) { editing.value = row.id; Object.assign(form, { name: row.name, description: row.description, environment_id: row.environment_id, case_ids: [...(row.case_ids || [])], enabled: row.enabled }); dialog.value = true }
async function save() {
  if (editing.value) await suiteApi.update(editing.value, form)
  else await suiteApi.create(form)
  ElMessage.success('已保存'); dialog.value = false; load()
}
async function remove(row: any) { await ElMessageBox.confirm(`删除计划「${row.name}」？`, '警告', { type: 'warning' }); await suiteApi.remove(row.id); load() }
async function open(id: number) { detail.value = await suiteApi.detail(id); drawer.value = true }

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">测试计划</h1><div class="page-desc">将用例组合为套件，绑定执行环境，统一发起批量执行</div></div>
      <el-button v-if="user.can('editor')" type="primary" @click="openCreate">新建计划</el-button>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-input v-model="query.keyword" placeholder="搜索计划" clearable style="width:240px" @keyup.enter="load" />
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" size="small">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="name" label="计划名称" min-width="200" />
        <el-table-column prop="case_count" label="用例数" width="100" />
        <el-table-column label="默认环境" width="160"><template #default="{ row }">{{ envs.find(e => e.id === row.environment_id)?.name || '-' }}</template></el-table-column>
        <el-table-column prop="description" label="说明" min-width="180" />
        <el-table-column label="启用" width="80"><template #default="{ row }"><el-tag :type="row.enabled ? 'success' : 'info'" size="small">{{ row.enabled ? '是' : '否' }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="open(row.id)">详情</el-button>
            <el-button v-if="user.can('editor')" link @click="openEdit(row)">编辑</el-button>
            <el-button v-if="user.can('editor')" link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-dialog v-model="dialog" :title="editing ? '编辑计划' : '新建计划'" width="640px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="计划名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="form.description" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="执行环境"><el-select v-model="form.environment_id" clearable style="width:100%"><el-option v-for="e in envs" :key="e.id" :label="e.name" :value="e.id" /></el-select></el-form-item>
        <el-form-item label="选择用例">
          <el-select v-model="form.case_ids" multiple filterable style="width:100%" placeholder="可多选">
            <el-option v-for="c in cases" :key="c.id" :label="`${c.case_no} ${c.name}`" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用"><el-switch v-model="form.enabled" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>

    <el-drawer v-model="drawer" title="测试计划详情" size="45%">
      <el-descriptions :column="1" border size="small" v-if="detail.id">
        <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
        <el-descriptions-item label="说明">{{ detail.description || '-' }}</el-descriptions-item>
        <el-descriptions-item label="环境ID">{{ detail.environment_id || '-' }}</el-descriptions-item>
        <el-descriptions-item label="用例数">{{ detail.case_ids?.length || 0 }}</el-descriptions-item>
      </el-descriptions>
    </el-drawer>
  </div>
</template>
