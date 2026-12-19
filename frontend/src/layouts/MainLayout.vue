<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useUiStore } from '@/stores/ui'

const router = useRouter()
const route = useRoute()
const user = useUserStore()
const ui = useUiStore()
const collapsed = ref(false)

const menus = {
  resource: [
    { path: '/projects', title: '项目管理', icon: 'Folder' },
    { path: '/applications', title: '应用端管理', icon: 'Iphone' },
    { path: '/environments', title: '环境管理', icon: 'Setting' },
    { path: '/capture', title: '流量录制', icon: 'VideoCamera' },
    { path: '/flows', title: '流量管理', icon: 'Connection' },
    { path: '/endpoints', title: '接口资产', icon: 'Grid' },
    { path: '/debug', title: '接口调试', icon: 'Tools' },
  ],
  test: [
    { path: '/pipeline', title: '链路测试', icon: 'Aim' },
    { path: '/cases', title: '测试用例', icon: 'Document' },
    { path: '/scenarios', title: '业务场景', icon: 'Share' },
    { path: '/suites', title: '测试计划', icon: 'Tickets' },
    { path: '/executions', title: '测试执行', icon: 'VideoPlay' },
    { path: '/reports', title: '测试报告', icon: 'DataAnalysis' },
    { path: '/ai', title: 'AI测试助手', icon: 'MagicStick' },
  ],
  system: [{ path: '/system', title: '系统管理', icon: 'Setting' }],
}
const sections = [
  { key: 'resource', label: '资源与流量' },
  { key: 'test', label: '测试闭环' },
  { key: 'system', label: '系统' },
]

const activePath = computed(() => route.path)
const currentTitle = computed(() => (route.meta.title as string) || '工作台')

onMounted(() => {
  user.loadProfile()
  if (!ui.loaded) ui.loadBranding()
})

async function logout() {
  user.logout()
  await router.push('/login')
}
</script>

<template>
  <el-container class="shell">
    <el-aside :width="collapsed ? '64px' : '220px'" class="aside">
      <div class="brand" :class="{ mini: collapsed }">
        <div class="brand-mark">{{ ui.branding.brand_logo_text || 'ATP' }}</div>
        <div v-if="!collapsed" class="brand-text">
          <strong>{{ ui.branding.brand_title }}</strong>
          <span v-if="ui.branding.brand_subtitle">{{ ui.branding.brand_subtitle }}</span>
        </div>
        <el-tooltip v-if="!collapsed" content="收起菜单" placement="right">
          <el-button class="collapse-btn" text :icon="'Fold'" @click="collapsed = true" />
        </el-tooltip>
      </div>
      <el-menu
        :default-active="activePath"
        :collapse="collapsed"
        :collapse-transition="false"
        router
        background-color="#111827"
        text-color="#cbd5e1"
        active-text-color="#ffffff"
        class="menu"
        :class="{ 'is-collapsed': collapsed }"
      >
        <!-- 工作台常驻入口，不随分组折叠或滚动消失 -->
        <el-menu-item index="/dashboard">
          <el-icon><DataBoard /></el-icon>
          <template #title>工作台</template>
        </el-menu-item>
        <template v-for="section in sections" :key="section.key">
          <div v-if="!collapsed" class="menu-group">{{ section.label }}</div>
          <div v-else class="menu-divider" />
          <el-menu-item
            v-for="item in menus[section.key as keyof typeof menus]"
            :key="item.path"
            :index="item.path"
          >
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.title }}</template>
          </el-menu-item>
        </template>
      </el-menu>
      <div class="aside-footer">
        <el-tooltip :content="collapsed ? '展开菜单' : '收起菜单'" placement="right">
          <el-button class="footer-btn" text :icon="collapsed ? 'Expand' : 'Fold'" @click="collapsed = !collapsed" />
        </el-tooltip>
      </div>
    </el-aside>
    <el-container class="main">
      <el-header class="header">
        <div class="header-left">
          <el-button text class="home-shortcut" @click="router.push('/dashboard')">
            <el-icon><HomeFilled /></el-icon><span>工作台</span>
          </el-button>
          <el-breadcrumb separator="/">
            <el-breadcrumb-item :to="{ path: '/dashboard' }">{{ ui.branding.app_name }}</el-breadcrumb-item>
            <el-breadcrumb-item>{{ currentTitle }}</el-breadcrumb-item>
          </el-breadcrumb>
        </div>
        <div class="header-right">
          <el-tag size="small" type="info">
            {{ user.profile?.role === 'admin' ? '管理员' : user.profile?.role === 'editor' ? '编辑者' : '只读用户' }}
          </el-tag>
          <span class="username" :title="user.profile?.display_name && user.profile.display_name !== user.profile?.username ? user.profile.display_name : ''">{{ user.profile?.username || '用户' }}</span>
          <el-button size="small" @click="logout">退出</el-button>
        </div>
      </el-header>
      <el-main class="content">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.shell { height: 100vh; }
.aside { background: #111827; transition: width .2s; overflow: hidden; display: flex; flex-direction: column; }
.brand { height: 64px; min-height: 64px; display: flex; align-items: center; gap: 10px; padding: 0 12px 0 16px; border-bottom: 1px solid #1f2937; }
.brand.mini { justify-content: center; padding: 0; }
.brand-mark { flex: none; width: 34px; height: 34px; border-radius: 8px; background: linear-gradient(135deg,#3b82f6,#6366f1); color:#fff; display:grid; place-items:center; font-weight:800; font-size:12px; }
.brand-text { flex: 1; min-width: 0; display: flex; flex-direction: column; color: #f9fafb; font-size: 14px; white-space: nowrap; overflow: hidden; }
.brand-text strong { overflow: hidden; text-overflow: ellipsis; }
.brand-text span { font-size: 11px; color: #9ca3af; overflow: hidden; text-overflow: ellipsis; }
.collapse-btn { flex: none; color: #9ca3af; padding: 6px; margin: 0; }
.menu { flex: 1; border-right: none; overflow-y: auto; overflow-x: hidden; scrollbar-width: thin; }
.menu::-webkit-scrollbar { width: 4px; }
.menu::-webkit-scrollbar-thumb { background: #374151; border-radius: 4px; }
/* 折叠态保留可滚动能力但隐藏滚动条，既不出现多余滚动条也不裁掉菜单项 */
.menu.is-collapsed { overflow-y: auto; scrollbar-width: none; }
.menu.is-collapsed::-webkit-scrollbar { display: none; }
.menu.is-collapsed .menu-divider { margin: 6px 12px; }
.menu-group { padding: 14px 20px 4px; font-size: 11px; color: #6b7280; letter-spacing: .08em; }
.menu-divider { height: 1px; margin: 8px 12px; background: #1f2937; }
.aside-footer { flex: none; height: 42px; display: flex; align-items: center; justify-content: center; border-top: 1px solid #1f2937; }
.footer-btn { color: #9ca3af; padding: 6px; margin: 0; }
.main { background: var(--bg); min-width: 0; }
.header { height: 56px; background: #fff; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; }
.header-left { display: flex; align-items: center; gap: 14px; min-width: 0; }
.home-shortcut { padding: 6px 8px; margin: 0; color: var(--text); }
.home-shortcut .el-icon { margin-right: 4px; }
.header-right { display: flex; align-items: center; gap: 10px; }
.username { font-weight: 600; }
.content { padding: 0; overflow: auto; }
</style>
