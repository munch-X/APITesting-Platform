<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { systemApi } from '@/api'
import { useUserStore } from '@/stores/user'
import { useUiStore } from '@/stores/ui'

const user = useUserStore()
const ui = useUiStore()
const route = useRoute()
const router = useRouter()
const isAdmin = computed(() => user.profile?.role === 'admin')

const TABS = ['runtime', 'logs', 'users', 'audit', 'branding', 'about'] as const
const tab = ref<string>((route.query.tab as string) || 'runtime')
if (!TABS.includes(tab.value as any)) tab.value = 'runtime'
watch(tab, (value) => router.replace({ path: '/system', query: { tab: value } }))
watch(() => route.query.tab, (value) => {
  const next = String(value || 'runtime')
  if (TABS.includes(next as any) && next !== tab.value) tab.value = next
})

const users = ref<any[]>([])
const audit = ref<any[]>([])
const logs = ref<any[]>([])
const config = ref<any>({})
const about = ref<any>({})
const totalUsers = ref(0)
const totalAudit = ref(0)
const totalLogs = ref(0)
const userQuery = reactive<any>({ page: 1, page_size: 20, keyword: '' })
const auditQuery = reactive<any>({ page: 1, page_size: 20, action: '' })
const logQuery = reactive<any>({ page: 1, page_size: 20, level: '', logger: '', keyword: '' })
const dialog = ref(false)
const editing = ref<number | null>(null)
const form = reactive<any>({ username: '', password: '', display_name: '', role: 'viewer', is_active: true })
const savingBranding = ref(false)
const brandForm = reactive<Record<string, string>>({})

const BRAND_FIELDS = [
  { key: 'app_name', label: '平台名称', tip: '浏览器标签标题与面包屑首项' },
  { key: 'brand_title', label: '左上角主文案', tip: '登录后侧栏顶部显示的名称' },
  { key: 'brand_subtitle', label: '左上角副文案', tip: '留空则不显示；技术栈信息已移至「关于」' },
  { key: 'brand_logo_text', label: 'Logo 文字', tip: '侧栏与登录页徽标内的短文字' },
  { key: 'login_title', label: '登录页标题', tip: '登录卡片的主标题' },
  { key: 'login_subtitle', label: '登录页副标题', tip: '登录标题下方的一句话说明' },
  { key: 'demo_text', label: '演示账号文案', tip: '登录页展示的演示账号说明，留空不显示' },
  { key: 'demo_account', label: '演示账号', tip: '与演示密码同时填写，登录页才出现一键填入入口；留空则隐藏' },
  { key: 'demo_password', label: '演示账号密码', tip: '仅用于演示账号一键填入，请只填写公开演示用途的账号' },
  { key: 'demo_link_text', label: '填入入口文案', tip: '一键填入链接的文字，留空则用「填入演示账号」' },
  { key: 'login_tip', label: '登录页提示', tip: '登录卡片底部的补充提示' },
  { key: 'footer_text', label: '页脚文案', tip: '登录页最底部文字' },
]

function syncBrandForm() {
  for (const f of BRAND_FIELDS) brandForm[f.key] = ui.branding[f.key as keyof typeof ui.branding] || ''
}

async function load() {
  // 布局的 loadProfile 是异步的，这里等角色确定后再决定请求哪些资源，避免结果索引错位
  if (!user.profile?.role) await user.loadProfile()
  const admin = user.profile?.role === 'admin'
  const tasks: Promise<any>[] = [systemApi.config(), systemApi.about()]
  if (admin) tasks.push(systemApi.users(userQuery), systemApi.auditLogs(auditQuery), systemApi.logs(logQuery))
  const results = await Promise.all(tasks)
  config.value = results[0] || {}
  about.value = results[1] || {}
  if (admin) {
    users.value = results[2].items; totalUsers.value = results[2].total
    audit.value = results[3].items; totalAudit.value = results[3].total
    logs.value = results[4].items; totalLogs.value = results[4].total
  }
  if (!ui.loaded) await ui.loadBranding()
  syncBrandForm()
}
function openCreate() { editing.value = null; Object.assign(form, { username: '', password: '', display_name: '', role: 'viewer', is_active: true }); dialog.value = true }
function openEdit(row: any) { editing.value = row.id; Object.assign(form, { username: row.username, password: '', display_name: row.display_name, role: row.role, is_active: row.is_active }); dialog.value = true }
async function save() {
  const payload: any = { display_name: form.display_name, role: form.role, is_active: form.is_active }
  if (editing.value) { if (form.password) payload.password = form.password; await systemApi.updateUser(editing.value, payload) }
  else await systemApi.createUser({ ...form })
  ElMessage.success('已保存'); dialog.value = false; load()
}
async function remove(row: any) { await ElMessageBox.confirm(`删除用户「${row.username}」？`, '警告', { type: 'warning' }); await systemApi.removeUser(row.id); load() }
async function purgeLogs() {
  const days = Number(config.value.log_retention_days || 7)
  await ElMessageBox.confirm(`清理 ${days} 天前的运行日志？该操作不可恢复。`, '警告', { type: 'warning' })
  await systemApi.purgeLogs(days)
  ElMessage.success('已清理过期运行日志')
  load()
}
async function saveBranding() {
  savingBranding.value = true
  try {
    await ui.saveBranding({ ...brandForm })
    ElMessage.success('界面配置已保存，页面已即时生效')
  } finally { savingBranding.value = false }
}
function resetBranding() { syncBrandForm(); ElMessage.info('已恢复为当前服务端配置') }

onMounted(load)
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">系统管理</h1><div class="page-desc">运行配置、运行日志、用户与角色、审计日志、界面配置与关于</div></div>
    </div>

    <el-tabs v-model="tab" type="border-card">
      <el-tab-pane name="runtime" label="运行配置">
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="平台名称">{{ config.app_name }}</el-descriptions-item>
          <el-descriptions-item label="运行环境">{{ config.env }}</el-descriptions-item>
          <el-descriptions-item label="日志级别">{{ config.log_level }}</el-descriptions-item>
          <el-descriptions-item label="日志存储">{{ config.log_to_db ? '数据库（运行日志页签）' : '仅控制台' }}</el-descriptions-item>
          <el-descriptions-item label="文件日志">{{ config.log_to_file ? '已开启 · ' + config.log_dir : '未开启（默认不生成 logs 目录）' }}</el-descriptions-item>
          <el-descriptions-item label="日志保留">{{ config.log_retention_days || '-' }} 天</el-descriptions-item>
          <el-descriptions-item label="数据库">{{ config.database_dialect }}</el-descriptions-item>
          <el-descriptions-item label="连接池 / 溢出">{{ config.db_pool_size }} / {{ config.db_max_overflow }}</el-descriptions-item>
          <el-descriptions-item label="Body 上限">{{ config.max_body_size }} bytes</el-descriptions-item>
          <el-descriptions-item label="采集上报地址" :span="2">{{ config.capture_api_base }}</el-descriptions-item>
          <el-descriptions-item label="域名白名单">{{ (config.allowed_target_hosts || []).join(', ') || '未限制' }}</el-descriptions-item>
          <el-descriptions-item label="AI">{{ config.ai_status }}<span v-if="config.ai_model"> · {{ config.ai_model }}</span></el-descriptions-item>
          <el-descriptions-item label="令牌有效期">{{ config.token_expire_minutes }} 分钟</el-descriptions-item>
          <el-descriptions-item label="AI 服务商">{{ config.ai_provider || '-' }}</el-descriptions-item>
        </el-descriptions>
        <div class="section-title">链路目标（来自运行配置，可换产品）</div>
        <el-descriptions :column="2" border size="small" v-if="config.pipeline_target">
          <el-descriptions-item label="名称">{{ config.pipeline_target.name }}</el-descriptions-item>
          <el-descriptions-item label="站点">{{ config.pipeline_target.base_url }}</el-descriptions-item>
          <el-descriptions-item label="登录接口">{{ config.pipeline_target.login_path }}</el-descriptions-item>
          <el-descriptions-item label="业务接口">{{ config.pipeline_target.biz_path }}</el-descriptions-item>
          <el-descriptions-item label="业务头">{{ config.pipeline_target.biz_headers }}</el-descriptions-item>
          <el-descriptions-item label="token 提取路径">{{ config.pipeline_target.token_path }}</el-descriptions-item>
          <el-descriptions-item label="凭据">{{ config.pipeline_target.credential_configured ? '已由环境变量注入' : '未配置（可在链路测试页临时填写）' }}</el-descriptions-item>
        </el-descriptions>
        <el-alert class="mt-16" type="info" :closable="false" title="运行配置来自环境变量 / .env，只读展示；敏感凭据永不回显" />
      </el-tab-pane>

      <el-tab-pane name="logs" label="运行日志">
        <div v-if="!isAdmin"><el-alert type="info" :closable="false" title="运行日志仅管理员可见" /></div>
        <template v-else>
          <div class="toolbar">
            <el-select v-model="logQuery.level" placeholder="全部级别" clearable style="width:130px" @change="load">
              <el-option v-for="l in ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']" :key="l" :label="l" :value="l" />
            </el-select>
            <el-input v-model="logQuery.logger" placeholder="按来源筛选" clearable style="width:180px" @keyup.enter="load" />
            <el-input v-model="logQuery.keyword" placeholder="按内容搜索" clearable style="width:220px" @keyup.enter="load" />
            <el-button type="primary" @click="load">查询</el-button>
            <el-button @click="purgeLogs">清理过期日志</el-button>
            <span class="muted" style="font-size:12px">运行日志默认写入数据库，不再生成 logs 目录</span>
          </div>
          <el-table :data="logs" size="small">
            <el-table-column prop="id" label="ID" width="80" />
            <el-table-column prop="created_at" label="时间" width="180" :formatter="$fmtCell" />
            <el-table-column prop="level" label="级别" width="95">
              <template #default="{ row }"><el-tag size="small" :type="row.level === 'ERROR' || row.level === 'CRITICAL' ? 'danger' : row.level === 'WARNING' ? 'warning' : 'info'">{{ row.level }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="logger" label="来源" width="180" />
            <el-table-column prop="message" label="内容" min-width="360" show-overflow-tooltip />
          </el-table>
          <el-pagination v-model:current-page="logQuery.page" :page-size="logQuery.page_size" :total="totalLogs" layout="total, prev, pager, next" style="margin-top:12px;justify-content:flex-end" @current-change="load" />
        </template>
      </el-tab-pane>

      <el-tab-pane name="users" label="用户管理">
        <div v-if="!isAdmin"><el-alert type="info" :closable="false" title="用户管理仅管理员可见" /></div>
        <template v-else>
          <div class="toolbar">
            <el-input v-model="userQuery.keyword" placeholder="搜索用户名/显示名" clearable style="width:220px" @keyup.enter="load" />
            <el-button type="primary" @click="load">查询</el-button>
            <el-button type="primary" @click="openCreate">新建用户</el-button>
          </div>
          <el-table :data="users" size="small">
            <el-table-column prop="id" label="ID" width="70" />
            <el-table-column prop="username" label="用户名" width="150" />
            <el-table-column prop="display_name" label="显示名" width="150" />
            <el-table-column prop="role" label="角色" width="110"><template #default="{ row }"><el-tag size="small" :type="row.role === 'admin' ? 'danger' : row.role === 'editor' ? 'warning' : 'info'">{{ row.role }}</el-tag></template></el-table-column>
            <el-table-column label="启用" width="80"><template #default="{ row }"><el-tag size="small" :type="row.is_active ? 'success' : 'info'">{{ row.is_active ? '是' : '否' }}</el-tag></template></el-table-column>
            <el-table-column prop="last_login_at" label="最后登录" width="180" :formatter="$fmtCell" />
            <el-table-column label="操作" width="130"><template #default="{ row }"><el-button link type="primary" @click="openEdit(row)">编辑</el-button><el-button link type="danger" @click="remove(row)">删除</el-button></template></el-table-column>
          </el-table>
          <el-pagination v-model:current-page="userQuery.page" :page-size="userQuery.page_size" :total="totalUsers" layout="total, prev, pager, next" style="margin-top:12px;justify-content:flex-end" @current-change="load" />
        </template>
      </el-tab-pane>

      <el-tab-pane name="audit" label="审计日志">
        <div v-if="!isAdmin"><el-alert type="info" :closable="false" title="审计日志仅管理员可见" /></div>
        <template v-else>
          <div class="toolbar">
            <el-input v-model="auditQuery.action" placeholder="按操作筛选" clearable style="width:220px" @keyup.enter="load" />
            <el-button type="primary" @click="load">查询</el-button>
          </div>
          <el-table :data="audit" size="small">
            <el-table-column prop="id" label="ID" width="70" />
            <el-table-column prop="actor" label="操作者" width="120" />
            <el-table-column prop="action" label="操作" width="200" />
            <el-table-column prop="resource_type" label="资源类型" width="150" />
            <el-table-column prop="resource_id" label="资源ID" width="110" />
            <el-table-column prop="ip" label="IP" width="130" />
            <el-table-column prop="created_at" label="时间" width="180" :formatter="$fmtCell" />
          </el-table>
          <el-pagination v-model:current-page="auditQuery.page" :page-size="auditQuery.page_size" :total="totalAudit" layout="total, prev, pager, next" style="margin-top:12px;justify-content:flex-end" @current-change="load" />
        </template>
      </el-tab-pane>

      <el-tab-pane name="branding" label="界面配置">
        <div v-if="!isAdmin"><el-alert type="info" :closable="false" title="界面配置仅管理员可修改，当前为只读展示" /></div>
        <el-form :model="brandForm" label-width="150px" :disabled="!isAdmin" class="brand-form">
          <el-form-item v-for="f in BRAND_FIELDS" :key="f.key" :label="f.label">
            <el-input v-model="brandForm[f.key]" :type="f.key === 'demo_password' ? 'password' : 'text'"
              :show-password="f.key === 'demo_password'" :placeholder="f.tip"
              :name="`brand-${f.key}`" autocomplete="off" />
            <div class="field-tip">{{ f.tip }}</div>
          </el-form-item>
        </el-form>
        <div v-if="isAdmin" class="mt-16">
          <el-button type="primary" :loading="savingBranding" @click="saveBranding">保存配置</el-button>
          <el-button @click="resetBranding">重置</el-button>
          <span class="muted" style="font-size:12px;margin-left:10px">保存后顶部名称、登录页文案即时生效，并写入数据库持久化</span>
        </div>
      </el-tab-pane>

      <el-tab-pane name="about" label="关于">
        <div class="about-head">
          <strong>{{ about.app_name }}</strong>
          <el-tag size="small">v{{ about.version }}</el-tag>
          <el-tag size="small" type="info">{{ about.env }}</el-tag>
        </div>
        <div class="section-title">技术栈</div>
        <el-table :data="about.stack || []" size="small">
          <el-table-column prop="layer" label="层次" width="150" />
          <el-table-column prop="name" label="组件" width="260" />
          <el-table-column prop="note" label="用途" />
        </el-table>
        <el-alert class="mt-16" type="info" :closable="false" title="平台名称、登录文案与演示账号可在「界面配置」中修改，切换测试产品无需改动前端代码" />
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="dialog" :title="editing ? '编辑用户' : '新建用户'" width="520px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="用户名" v-if="!editing"><el-input v-model="form.username" /></el-form-item>
        <el-form-item :label="editing ? '新密码(可选)' : '密码'"><el-input v-model="form.password" type="password" show-password /></el-form-item>
        <el-form-item label="显示名"><el-input v-model="form.display_name" /></el-form-item>
        <el-form-item label="角色"><el-select v-model="form.role"><el-option label="viewer" value="viewer" /><el-option label="editor" value="editor" /><el-option label="admin" value="admin" /></el-select></el-form-item>
        <el-form-item label="启用"><el-switch v-model="form.is_active" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<style scoped>
.section-title { font-size: 14px; font-weight: 600; margin: 18px 0 10px; }
.brand-form { max-width: 720px; margin-top: 8px; }
.field-tip { font-size: 12px; color: var(--muted); line-height: 1.5; margin-top: 2px; }
.about-head { display: flex; align-items: center; gap: 10px; font-size: 16px; }
</style>
