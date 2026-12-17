import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import './styles.css'
import App from './App.vue'
import router from './router'
import { formatDateTime, fmtCell } from './utils/format'

const app = createApp(App)
app.config.globalProperties.$fmt = formatDateTime
app.config.globalProperties.$fmtCell = fmtCell
for (const [name, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(name, component as any)
}
app.use(createPinia())
app.use(router)
app.use(ElementPlus, { locale: zhCn })
app.mount('#app')
