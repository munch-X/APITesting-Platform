import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi } from '@/api'

export const useUserStore = defineStore('user', () => {
  const token = ref(localStorage.getItem('api_platform_token') || '')
  const profile = ref<Record<string, any>>({})

  async function login(username: string, password: string) {
    const data: any = await authApi.login({ username, password })
    token.value = data.access_token
    localStorage.setItem('api_platform_token', data.access_token)
    profile.value = data.user || {}
    return data
  }

  async function loadProfile() {
    if (!token.value) return
    try {
      profile.value = (await authApi.me()) as any
    } catch {
      logout()
    }
  }

  function logout() {
    token.value = ''
    profile.value = {}
    localStorage.removeItem('api_platform_token')
  }

  function can(role: 'editor' | 'admin') {
    const rank: Record<string, number> = { viewer: 1, editor: 2, admin: 3 }
    return (rank[profile.value.role] || 0) >= rank[role]
  }

  return { token, profile, login, logout, loadProfile, can }
})
