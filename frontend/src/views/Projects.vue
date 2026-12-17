<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { projectApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ page: 1, page_size: 20, keyword: '', status: '' })
const dialog = ref(false)
const editing = ref<number | null>(null)
const form = reactive({ code: '', name: '', description: '', owner: '', status: 'active' })

async function load() {
  loading.value = true
  try {
    const data: any = await projectApi.list(query)
    rows.value = data.items
    total.value = data.total
  } finally { loading.value = false }
}

function openCreate() {
  editing.value = null
  Object.assign(form, { code: '', name: '', description: '', owner: '', status: 'active' })
  dialog.value = true
}
function openEdit(row: any) {
  editing.value = row.id
  Object.assign(form, { code: row.code, name: row.name, description: row.description, owner: row.owner, status: row.status })
  dialog.value = true
}
async function save() {
  if (editing.value) await projectApi.update(editing.value, { name: form.name, description: form.description, owner: form.owner, status: form.status })
  else await projectApi.create(form)
  ElMessage.success('已保存')
  dialog.value = false
  load()
}
async function remove(row: any) {
  await ElMessageBox.confirm(`确认删除项目「${row.name}」？`, '警告', { type: 'warning' })
  await projectApi.remove(row.id)
  ElMessage.success('已删除')
  load()
}
onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">项目管理</h1><div class="page-desc">项目编码、环境与应用端归属的基础单元</div></div>
      <el-button v-if="user.can('editor')" type="primary" @click="openCreate">新建项目</el-button>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-input v-model="query.keyword" placeholder="搜索编码/名称/负责人" clearable style="width:260px" @keyup.enter="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width:120px">
          <el-option label="active" value="active" /><el-option label="archived" value="archived" />
        </el-select>
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="code" label="项目编码" width="150" />
        <el-table-column prop="name" label="项目名称" min-width="160" />
        <el-table-column prop="owner" label="负责人" width="120" />
        <el-table-column prop="status" label="状态" width="100"><template #default="{ row }"><el-tag size="small" :type="row.status === 'active' ? 'success' : 'info'">{{ row.status }}</el-tag></template></el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="180" :formatter="$fmtCell" />
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button v-if="user.can('editor')" link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="user.can('editor')" link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total"
        layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-dialog v-model="dialog" :title="editing ? '编辑项目' : '新建项目'" width="520px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="项目编码" v-if="!editing"><el-input v-model="form.code" placeholder="字母数字下划线" /></el-form-item>
        <el-form-item label="项目名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="负责人"><el-input v-model="form.owner" /></el-form-item>
        <el-form-item label="状态"><el-select v-model="form.status"><el-option label="active" value="active" /><el-option label="archived" value="archived" /></el-select></el-form-item>
        <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>
  </div>
</template>
