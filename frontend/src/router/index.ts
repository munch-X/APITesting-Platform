import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

const layout = () => import('@/layouts/MainLayout.vue')

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'Login', component: () => import('@/views/Login.vue'), meta: { public: true } },
  {
    path: '/',
    component: layout,
    redirect: '/dashboard',
    children: [
      { path: 'dashboard', name: '工作台', component: () => import('@/views/Dashboard.vue'), meta: { title: '工作台', icon: 'DataBoard' } },
      { path: 'projects', name: '项目管理', component: () => import('@/views/Projects.vue'), meta: { title: '项目管理', icon: 'Folder' } },
      { path: 'applications', name: '应用端管理', component: () => import('@/views/Applications.vue'), meta: { title: '应用端管理', icon: 'Iphone' } },
      { path: 'environments', name: '环境管理', component: () => import('@/views/Environments.vue'), meta: { title: '环境管理', icon: 'Setting' } },
      { path: 'capture', name: '流量录制', component: () => import('@/views/Capture.vue'), meta: { title: '流量录制', icon: 'VideoCamera' } },
      { path: 'flows', name: '流量管理', component: () => import('@/views/Flows.vue'), meta: { title: '流量管理', icon: 'Connection' } },
      { path: 'endpoints', name: '接口资产', component: () => import('@/views/Endpoints.vue'), meta: { title: '接口资产', icon: 'Grid' } },
      { path: 'debug', name: '接口调试', component: () => import('@/views/Debug.vue'), meta: { title: '接口调试', icon: 'Tools' } },
      { path: 'pipeline', name: '链路测试', component: () => import('@/views/Pipeline.vue'), meta: { title: '链路测试', icon: 'Aim' } },
      { path: 'cases', name: '测试用例', component: () => import('@/views/Cases.vue'), meta: { title: '测试用例', icon: 'Document' } },
      { path: 'scenarios', name: '业务场景', component: () => import('@/views/Scenarios.vue'), meta: { title: '业务场景', icon: 'Share' } },
      { path: 'suites', name: '测试计划', component: () => import('@/views/Suites.vue'), meta: { title: '测试计划', icon: 'Tickets' } },
      { path: 'executions', name: '测试执行', component: () => import('@/views/Executions.vue'), meta: { title: '测试执行', icon: 'VideoPlay' } },
      { path: 'reports', name: '测试报告', component: () => import('@/views/Reports.vue'), meta: { title: '测试报告', icon: 'DataAnalysis' } },
      { path: 'ai', name: 'AI测试助手', component: () => import('@/views/AiAssistant.vue'), meta: { title: 'AI测试助手', icon: 'MagicStick' } },
      { path: 'system', name: '系统管理', component: () => import('@/views/System.vue'), meta: { title: '系统管理', icon: 'Setting' } },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  const token = localStorage.getItem('api_platform_token')
  if (!to.meta.public && !token) return { path: '/login', query: { redirect: to.fullPath } }
  if (to.path === '/login' && token) return { path: '/dashboard' }
})

export default router
