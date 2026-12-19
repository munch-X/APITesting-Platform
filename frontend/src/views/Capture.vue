<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { captureApi } from '@/api'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const rows = ref<any[]>([])
const total = ref(0)
const loading = ref(false)
const stats = ref<any>({})
const query = reactive({ page: 1, page_size: 20, status: '', keyword: '' })
const dialog = ref(false)
const form = reactive<any>({ name: '', target_url: '', project_id: null, application_id: null, proxy_port: 8888, config: '' })
const cmdDialog = ref(false)
const command = ref<any>({})
const guideType = ref('web')
const currentGuide = computed(() => command.value?.client_setup_guides?.[guideType.value] || command.value?.client_setup || null)
function currentGuideLabel(key: string) { return command.value?.client_setup_guides?.[key]?.name || key }
const caDialog = ref(false)
const caInfo = ref<any>({})
let timer: ReturnType<typeof setInterval> | null = null

const DEFAULT_CONFIG = '{\n  "domain_whitelist": [],\n  "filter_static": true\n}'

async function load() {
  loading.value = true
  try {
    const [list, st] = await Promise.all([captureApi.sessions(query), captureApi.stats()]) as any[]
    rows.value = list.items; total.value = list.total; stats.value = st
  } finally { loading.value = false }
}

function targetHost(url: string): string {
  if (!url.trim()) return ''
  try { return new URL(url.includes('://') ? url.trim() : 'https://' + url.trim()).hostname } catch { return '' }
}

/** 目标站点 → 域名白名单 + 默认会话名，避免手工写 JSON。 */
function mergeTarget(config: any): any {
  const cfg = { ...(config || {}) }
  const host = targetHost(form.target_url)
  if (host) {
    const list = Array.isArray(cfg.domain_whitelist) ? [...cfg.domain_whitelist] : []
    if (!list.includes(host)) list.push(host)
    cfg.domain_whitelist = list
  }
  if (cfg.filter_static === undefined) cfg.filter_static = true
  return cfg
}

function openCreate() {
  Object.assign(form, {
    name: '', target_url: '', project_id: null, application_id: null,
    proxy_port: 8888, config: DEFAULT_CONFIG,
  })
  dialog.value = true
}
function applyTarget() {
  const host = targetHost(form.target_url)
  if (!host) { ElMessage.warning('请输入合法的目标站点 URL，如 https://example.com/'); return }
  form.config = JSON.stringify(mergeTarget(safeParse(form.config)), null, 2)
  if (!form.name) form.name = `${host} 录制`
  ElMessage.success(`已把 ${host} 加入域名白名单`)
}
function safeParse(text: string): any {
  try { return JSON.parse(text || '{}') } catch { return {} }
}
async function create() {
  let config: any
  try { config = JSON.parse(form.config || '{}') } catch { ElMessage.error('过滤配置不是合法 JSON'); return }
  config = mergeTarget(config)
  await captureApi.createSession({
    name: form.name || `${targetHost(form.target_url) || '未命名'} 录制`,
    project_id: form.project_id, application_id: form.application_id,
    proxy_port: Number(form.proxy_port), config,
  })
  ElMessage.success('录制会话已创建'); dialog.value = false; load()
}
async function start(row: any) {
  try {
    const res: any = await captureApi.start(row.id)
    ElMessage.success(`mitmdump 已启动｜客户端代理 ${res?.proxy || ''}｜上报 ${res?.api_base || ''}`)
  } catch {
    // 统一拦截器已展示服务端真实原因（如未找到 mitmdump）
  }
  load()
}
async function stop(row: any) { await captureApi.stop(row.id); ElMessage.success('已停止'); load() }
async function remove(row: any) { await ElMessageBox.confirm(`删除会话「${row.name}」？`, '警告', { type: 'warning' }); await captureApi.removeSession(row.id); load() }
async function showCommand(row: any) {
  command.value = await captureApi.command(row.id)
  guideType.value = command.value?.client_type || 'web'
  cmdDialog.value = true
}
async function showCa() { caInfo.value = await captureApi.caCert(); caDialog.value = true }
async function copyCommand() {
  try { await navigator.clipboard.writeText(command.value.command || ''); ElMessage.success('启动命令已复制') }
  catch { ElMessage.warning('复制失败，请手动选中文本') }
}
const verifyCommand = computed(() => {
  let host = ''
  try { host = JSON.parse(command.value?.env?.CAPTURE_DOMAIN_WHITELIST || '[]')[0] || '' } catch { /* ignore */ }
  const proxy = command.value?.proxy || ''
  if (!proxy) return ''
  return `curl --noproxy "" -x ${proxy} -k https://${host || '目标域名'}/`
})
async function copyVerify() {
  try { await navigator.clipboard.writeText(verifyCommand.value); ElMessage.success('验证命令已复制') }
  catch { ElMessage.warning('复制失败，请手动选中文本') }
}
function domains(row: any): string { return (row.config?.domain_whitelist || []).join(', ') || '全部域名' }
function proxyAddr(row: any): string {
  const host = row.proxy_host === '0.0.0.0' ? '127.0.0.1' : row.proxy_host
  return `${host}:${row.proxy_port}`
}

onMounted(() => {
  load()
  // 有运行中会话时自动刷新流量数/状态
  timer = setInterval(() => { if (stats.value.running) load() }, 5000)
})
onUnmounted(() => { if (timer) clearInterval(timer) })
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div><h1 class="page-title">流量录制</h1><div class="page-desc">采集会话：真实流量经本地持久化队列可靠上报，目标站点由会话配置决定</div></div>
      <div>
        <el-tag class="stat-tag">会话 {{ stats.sessions ?? 0 }}</el-tag>
        <el-tag type="success" class="stat-tag">运行中 {{ stats.running ?? 0 }}</el-tag>
        <el-tag type="primary" class="stat-tag">流量 {{ stats.flows ?? 0 }}</el-tag>
        <el-button @click="showCa">CA 证书说明</el-button>
        <el-button v-if="user.can('editor')" type="primary" @click="openCreate">新建会话</el-button>
      </div>
    </div>
    <div class="panel">
      <div class="toolbar">
        <el-input v-model="query.keyword" placeholder="搜索会话名称/ID" clearable style="width:240px" @keyup.enter="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width:130px">
          <el-option v-for="s in ['created','running','stopped','error']" :key="s" :label="s" :value="s" />
        </el-select>
        <el-button type="primary" @click="load">查询</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" size="small">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="name" label="会话名称" min-width="150" />
        <el-table-column prop="capture_id" label="采集ID" width="130"><template #default="{ row }"><code>{{ row.capture_id.slice(0, 12) }}</code></template></el-table-column>
        <el-table-column label="目标域名" min-width="150"><template #default="{ row }">{{ domains(row) }}</template></el-table-column>
        <el-table-column label="代理地址" width="160"><template #default="{ row }"><code>{{ proxyAddr(row) }}</code></template></el-table-column>
        <el-table-column prop="flow_count" label="流量数" width="90" />
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="row.status === 'running' ? 'success' : row.status === 'error' ? 'danger' : 'info'" size="small">{{ row.status }}</el-tag>
            <div v-if="row.error_message" class="err-text" :title="row.error_message">{{ row.error_message }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="180" :formatter="$fmtCell" />
        <el-table-column label="操作" width="260" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="showCommand(row)">启动命令</el-button>
            <template v-if="user.can('editor')">
              <el-button v-if="row.status !== 'running'" link type="success" @click="start(row)">启动</el-button>
              <el-button v-else link type="warning" @click="stop(row)">停止</el-button>
              <el-button link type="danger" @click="remove(row)">删除</el-button>
            </template>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-model:current-page="query.page" :page-size="query.page_size" :total="total" layout="total, prev, pager, next" style="margin-top:14px;justify-content:flex-end" @current-change="load" />
    </div>

    <el-dialog v-model="dialog" title="新建录制会话" width="660px">
      <el-form :model="form" label-width="110px">
        <el-form-item label="目标站点">
          <div style="display:flex;gap:8px;width:100%">
            <el-input v-model="form.target_url" placeholder="https://example.com/ （录入后自动生成域名白名单）" @keyup.enter="applyTarget" />
            <el-button @click="applyTarget">解析</el-button>
          </div>
        </el-form-item>
        <el-form-item label="会话名称"><el-input v-model="form.name" placeholder="留空则按域名自动生成" /></el-form-item>
        <el-form-item label="代理端口"><el-input-number v-model="form.proxy_port" :min="1024" :max="65535" /></el-form-item>
        <el-form-item label="过滤配置(JSON)"><el-input v-model="form.config" type="textarea" :rows="6" /></el-form-item>
      </el-form>
      <div class="hint">HTTPS 站点需在客户端安装 CA 证书（见「CA 证书说明」）；静态资源默认过滤，只保留接口流量。</div>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="create">创建</el-button></template>
    </el-dialog>

    <el-dialog v-model="cmdDialog" title="采集机启动命令" width="820px">
      <div class="kv-grid">
        <div class="kv"><span>客户端代理</span><code>{{ command.proxy }}</code></div>
        <div class="kv"><span>上报地址</span><code>{{ command.api_base }}</code></div>
      </div>
      <div class="hint" style="margin-top:12px">在采集机上执行该命令；环境变量中的令牌已脱敏显示，技术栈详见「系统管理 → 关于」。</div>
      <el-input :model-value="command.command" type="textarea" :rows="4" readonly />
      <el-button style="margin-top:8px" @click="copyCommand">复制启动命令</el-button>
      <div class="hint" style="margin-top:14px">客户端验证命令（把请求经代理发出，即可在「流量管理 / 接口资产」看到真实接口；HTTPS 需先信任 CA）：</div>
      <el-input :model-value="verifyCommand" readonly />
      <el-button style="margin-top:8px" @click="copyVerify">复制验证命令</el-button>
      <el-divider content-position="left">客户端接入指引（按端型）</el-divider>
      <div style="display:flex;gap:10px;align-items:center;margin-bottom:10px">
        <span class="muted" style="font-size:12px">端型</span>
        <el-select v-model="guideType" style="width:220px" size="small">
          <el-option v-for="(_, key) in (command.client_setup_guides || {})" :key="key" :label="currentGuideLabel(String(key))" :value="String(key)" />
        </el-select>
        <span class="hint" v-if="command.client_type">本会话绑定端型：{{ currentGuideLabel(command.client_type) }}</span>
      </div>
      <template v-if="currentGuide">
        <div class="hint" style="margin-bottom:8px">{{ currentGuide.description }}</div>
        <ol style="margin:0 0 10px 18px;padding:0">
          <li v-for="(s, i) in currentGuide.steps" :key="i" style="font-size:12px;line-height:1.8">{{ s }}</li>
        </ol>
        <div class="hint"><b>CA 证书：</b>{{ currentGuide.cert_setup }}</div>
        <div class="hint" style="margin-top:6px"><b>注意事项：</b>{{ (currentGuide.notes || []).join('；') }}</div>
        <div class="hint" style="margin-top:6px"><b>默认请求头：</b></div>
        <pre class="code-block">{{ JSON.stringify(currentGuide.default_headers || {}, null, 2) }}</pre>
      </template>
      <div class="hint" style="margin-top:12px">环境变量（敏感项已隐藏）：</div>
      <pre class="code-block">{{ JSON.stringify(command.env || {}, null, 2) }}</pre>
    </el-dialog>

    <el-dialog v-model="caDialog" title="HTTPS 证书安装说明" width="640px">
      <ol>
        <li>启动 mitmdump 后，在客户端浏览器访问 <code>http://mitm.it</code> 下载对应平台 CA 证书。</li>
        <li>客户端设置 HTTP 代理为平台显示的 <code>代理IP:端口</code>。</li>
        <li>录制流量先写入采集机本地 SQLite 队列，后端恢复后幂等补传，不会因服务重启丢失。</li>
      </ol>
      <div class="hint" style="margin-top:10px"><b>分端证书与代理说明：</b></div>
      <div v-for="(text, key) in (caInfo.instructions || {})" :key="key" class="hint" style="margin-bottom:4px">
        <b>{{ key }}</b>：{{ text }}
      </div>
      <div class="hint" style="margin-top:10px">Android 7+ / iOS / 小程序真机的完整步骤见「应用端管理 → 接入指引」或采集机启动命令弹窗。</div>
    </el-dialog>
  </div>
</template>

<style scoped>
.stat-tag { margin-right: 8px; }
.hint { color: var(--muted); font-size: 13px; margin-bottom: 8px; }
.code-block { background: #f3f4f6; padding: 12px; border-radius: 6px; font-size: 12px; overflow: auto; }
.err-text { color: #dc2626; font-size: 11px; max-width: 100px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kv-grid { display: flex; gap: 24px; flex-wrap: wrap; }
.kv { display: flex; gap: 8px; align-items: center; font-size: 13px; }
.kv span { color: var(--muted); }
</style>
