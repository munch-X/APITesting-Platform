<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { appApi, projectApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const projects = ref<any[]>([])
const profiles = ref<any[]>([])
const query = reactive({ page: 1, page_size: 20, keyword: '', app_type: '' })
const dialog = ref(false)
const editing = ref<number | null>(null)
const form = reactive({ project_id: null as number | null, name: '', app_type: 'web', package_name: '', description: '' })
const guide = ref<any>(null)
const guideDialog = ref(false)

const typeName = (key: string) => profiles.value.find((p: any) => p.key === key)?.name || key
const clientTypes = computed(() => profiles.value.map((p: any) => p.key))
const typeSummary = computed(() => {
  const counts: Record<string, number> = {}
  for (const k of clientTypes.value) counts[k] = 0
  for (const r of rows.value) if (r.app_type in counts) counts[r.app_type] += 1
  return clientTypes.value.map((k: string) => ({ key: k, name: typeName(k), count: counts[k] || 0 }))
})

async function load() {
  loading.value = true
  try {
    const data: any = await appApi.list(query)
    rows.value = data.items
    total.value = data.total
  } finally { loading.value = false }
}

async function loadMeta() {
  const [p, ps]: any[] = await Promise.all([
    projectApi.list({ page: 1, page_size: 200 }),
    appApi.clientProfiles(),
  ])
  projects.value = p.items || []
  profiles.value = ps.profiles || []
}

function openCreate() {
  editing.value = null
  Object.assign(form, { project_id: projects.value[0]?.id || null, name: '', app_type: 'web', package_name: '', description: '' })
  dialog.value = true
}
function openEdit(row: any) {
  editing.value = row.id
  Object.assign(form, { project_id: row.project_id, name: row.name, app_type: row.app_type, package_name: row.package_name, description: row.description })
  dialog.value = true
}
async function save() {
  if (!form.project_id || !form.name) { ElMessage.warning('请选择项目并填写应用端名称'); return }
  if (editing.value) await appApi.update(editing.value, { name: form.name, app_type: form.app_type, package_name: form.package_name, description: form.description })
  else await appApi.create(form)
  ElMessage.success('已保存')
  dialog.value = false
  load()
}
async function remove(row: any) {
  await ElMessageBox.confirm(`确认删除应用端「${row.name}」？`, '警告', { type: 'warning' })
  await appApi.remove(row.id)
  ElMessage.success('已删除')
  load()
}
async function showGuide(key: string) {
  guide.value = await appApi.clientSetup(key)
  guideDialog.value = true
}
onMounted(async () => { await loadMeta(); await load() })
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">应用端管理</h1><div class="page-desc">统一管理 Web、Android、iOS、小程序与 H5 的接口来源，采集与调试按端配置</div></div>
      <el-button v-if="user.can('editor')" type="primary" @click="openCreate">新建应用端</el-button>
    </div>

    <div class="panel" style="margin-bottom:14px">
      <div class="hint" style="margin-bottom:10px">平台不局限于 Web 端：每种端型的代理配置、CA 信任方式与默认请求头都不同，点击卡片查看接入指引。</div>
      <div style="display:flex;gap:10px;flex-wrap:wrap">
        <el-card v-for="s in typeSummary" :key="s.key" shadow="never" style="flex:1;min-width:150px;cursor:pointer" @click="showGuide(s.key)">
          <div style="font-weight:600">{{ s.name }}</div>
          <div class="muted" style="font-size:12px;margin-top:4px">已登记 {{ s.count }} 个 · 查看接入指引 →</div>
        </el-card>
      </div>
    </div>

    <div class="panel">
      <div class="toolbar">
        <el-input v-model="query.keyword" placeholder="搜索名称/包名" clearable style="width:220px" @keyup.enter="load" />
        <el-select v-model="query.app_type" placeholder="端型" clearable style="width:150px">
          <el-option v-for="p in profiles" :key="p.key" :label="p.name" :value="p.key" />
        </el-select>
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="name" label="应用端名称" min-width="160" />
        <el-table-column label="端型" width="150">
          <template #default="{ row }"><el-tag size="small" effect="plain">{{ typeName(row.app_type) }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="package_name" label="包名 / AppID" min-width="180" />
        <el-table-column prop="description" label="说明" min-width="180" show-overflow-tooltip />
        <el-table-column prop="created_at" label="创建时间" width="180" :formatter="$fmtCell" />
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="showGuide(row.app_type)">接入指引</el-button>
            <el-button v-if="user.can('editor')" link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="user.can('editor')" link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total"
        layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-dialog v-model="dialog" :title="editing ? '编辑应用端' : '新建应用端'" width="540px">
      <el-form :model="form" label-width="110px">
        <el-form-item label="所属项目" v-if="!editing">
          <el-select v-model="form.project_id" style="width:100%">
            <el-option v-for="p in projects" :key="p.id" :label="`${p.code} · ${p.name}`" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="应用端名称"><el-input v-model="form.name" placeholder="如：商城 App / 会员小程序" /></el-form-item>
        <el-form-item label="端型">
          <el-select v-model="form.app_type" style="width:100%">
            <el-option v-for="p in profiles" :key="p.key" :label="p.name" :value="p.key" />
          </el-select>
        </el-form-item>
        <el-form-item label="包名 / AppID"><el-input v-model="form.package_name" placeholder="Android 包名 / iOS Bundle ID / 小程序 AppID" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="form.description" type="textarea" :rows="3" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="guideDialog" :title="`${guide?.name || ''} · 接入指引`" width="760px">
      <template v-if="guide">
        <div class="hint" style="margin-bottom:10px">{{ guide.description }}</div>
        <el-steps direction="vertical" :active="guide.steps.length" style="margin-bottom:14px">
          <el-step v-for="(s, i) in guide.steps" :key="i" :title="`第 ${i + 1} 步`" :description="s" />
        </el-steps>
        <div class="hint"><b>CA 证书：</b>{{ guide.cert_setup }}</div>
        <div class="hint" style="margin-top:8px"><b>注意事项：</b></div>
        <ul style="margin:4px 0 12px 18px;padding:0"><li v-for="(n, i) in guide.notes" :key="i" class="muted" style="font-size:12px;line-height:1.7">{{ n }}</li></ul>
        <div class="hint"><b>该端默认请求头（调试 / 用例生成会自动注入，显式填写优先）：</b></div>
        <pre class="code-block">{{ JSON.stringify(guide.default_headers || {}, null, 2) }}</pre>
      </template>
      <template #footer><el-button type="primary" @click="guideDialog = false">知道了</el-button></template>
    </el-dialog>
  </div>
</template>
