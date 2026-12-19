import { defineStore } from 'pinia'
import { ref } from 'vue'
import { systemApi } from '@/api'

export interface Branding {
  app_name: string
  brand_title: string
  brand_subtitle: string
  brand_logo_text: string
  login_title: string
  login_subtitle: string
  login_tip: string
  demo_text: string
  demo_account: string
  demo_password: string
  demo_link_text: string
  footer_text: string
}

// 仅作后端未就绪时的占位，真实值一律来自 /system/branding，页面不写死产品信息
const fallback: Branding = {
  app_name: 'APITesting-Platform',
  brand_title: 'APITesting-Platform',
  brand_subtitle: '接口自动化测试平台',
  brand_logo_text: 'ATP',
  login_title: 'APITesting-Platform',
  login_subtitle: '接口自动化测试 · 流量录制 · 用例生成 · 自动执行',
  login_tip: '',
  demo_text: '',
  demo_account: '',
  demo_password: '',
  demo_link_text: '',
  footer_text: '',
}

export const useUiStore = defineStore('ui', () => {
  const branding = ref<Branding>({ ...fallback })
  const loaded = ref(false)

  async function loadBranding() {
    try {
      const data: any = await systemApi.branding()
      if (data && typeof data === 'object') branding.value = { ...fallback, ...data }
    } catch {
      // 后端暂不可达时保留占位值，登录页仍可渲染
    }
    document.title = branding.value.app_name || branding.value.brand_title
    loaded.value = true
  }

  async function saveBranding(values: Partial<Branding>) {
    const data: any = await systemApi.updateBranding({ values })
    branding.value = { ...branding.value, ...(data || values) }
    document.title = branding.value.app_name || branding.value.brand_title
    return data
  }

  return { branding, loaded, loadBranding, saveBranding }
})
