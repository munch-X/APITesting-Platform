import axios from 'axios'
import { ElMessage } from 'element-plus'

// 响应拦截器已解包统一信封 {code,message,data}，故对外类型是 Promise<data>
interface ApiClient {
  get(url: string, config?: any): Promise<any>
  post(url: string, data?: any, config?: any): Promise<any>
  put(url: string, data?: any, config?: any): Promise<any>
  delete(url: string, config?: any): Promise<any>
}

const TOKEN_KEY = 'api_platform_token'
const LOGIN_ENDPOINT = '/auth/login'
let unauthorizedRedirecting = false

const client = axios.create({
  baseURL: '/api/v1',
  timeout: 120000,
})
const http = client as unknown as ApiClient

function isLoginRequest(config: any): boolean {
  return String(config?.url || '').includes(LOGIN_ENDPOINT)
}

/** 401 统一处理：登录接口只提示真实原因，其它接口才按"登录过期"清理并跳转。 */
function handleUnauthorized(message: string, config: any) {
  if (isLoginRequest(config)) {
    // 登录失败（用户名或密码错误）不应清 token、不应跳转，更不能误报"登录已过期"
    ElMessage.error(message || '用户名或密码错误')
    return
  }
  localStorage.removeItem(TOKEN_KEY)
  if (unauthorizedRedirecting) return
  unauthorizedRedirecting = true
  ElMessage.error('登录已过期，请重新登录')
  if (location.pathname !== '/login') {
    const redirect = encodeURIComponent(location.pathname + location.search)
    location.href = `/login?redirect=${redirect}`
  } else {
    unauthorizedRedirecting = false
  }
}

client.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY)
  // 登录请求不携带旧的 Authorization，避免残留 token 干扰
  if (token && !isLoginRequest(config)) config.headers.Authorization = `Bearer ${token}`
  return config
})

client.interceptors.response.use(
  (response) => {
    const payload = response.data
    if (payload && typeof payload === 'object' && 'code' in payload) {
      if (payload.code === 0) return payload.data
      if (payload.code === 401) {
        handleUnauthorized(payload.message || '登录已过期，请重新登录', response.config)
      } else {
        ElMessage.error(payload.message || '请求失败')
      }
      return Promise.reject(new Error(payload.message || '请求失败'))
    }
    return payload
  },
  (error) => {
    const data = error.response?.data
    const serverMessage = data?.message || data?.detail
    if (error.response?.status === 401) {
      handleUnauthorized(String(serverMessage || '登录已过期，请重新登录'), error.config)
    } else if (serverMessage) {
      ElMessage.error(String(serverMessage).slice(0, 300))
    } else {
      ElMessage.error(error.message || '网络异常')
    }
    return Promise.reject(error)
  },
)

export default http
