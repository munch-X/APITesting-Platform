<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { useUiStore } from '@/stores/ui'

const router = useRouter()
const route = useRoute()
const store = useUserStore()
const ui = useUiStore()
const form = ref({ username: '', password: '' })
const loading = ref(false)

// 演示区域完全由「界面配置」驱动：账号与密码都配置才出现一键填入入口
const showDemoEntry = computed(() => Boolean(ui.branding.demo_account && ui.branding.demo_password))
const showDemoArea = computed(() => Boolean(ui.branding.demo_text || showDemoEntry.value))
const demoLinkText = computed(() => ui.branding.demo_link_text || '填入演示账号')

// 只接受站内相对路径，避免 /login?redirect=https://evil.com 之类开放重定向
function safeRedirect(raw: unknown): string {
  const value = typeof raw === 'string' ? raw : ''
  if (!value.startsWith('/') || value.startsWith('//') || value.includes('\\')) return '/dashboard'
  return value
}

function fillDemo() {
  form.value.username = ui.branding.demo_account
  form.value.password = ui.branding.demo_password
}

async function submit() {
  loading.value = true
  try {
    await store.login(form.value.username, form.value.password)
    ElMessage.success('登录成功')
    router.push(safeRedirect(route.query.redirect))
  } catch {
    // 错误提示由统一拦截器按服务端 message 展示（如"用户名或密码错误"）
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <div class="login-head">
        <div class="login-logo">{{ ui.branding.brand_logo_text || 'ATP' }}</div>
        <h1>{{ ui.branding.login_title }}</h1>
        <p v-if="ui.branding.login_subtitle">{{ ui.branding.login_subtitle }}</p>
      </div>
      <el-form :model="form" label-position="top" @keyup.enter="submit">
        <el-form-item label="用户名">
          <el-input v-model="form.username" size="large" placeholder="请输入用户名" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" size="large" type="password" show-password placeholder="请输入密码" />
        </el-form-item>
        <el-button type="primary" size="large" style="width:100%" :loading="loading" @click="submit">登录</el-button>
      </el-form>
      <div v-if="showDemoArea" class="login-tip">
        <span v-if="ui.branding.demo_text">{{ ui.branding.demo_text }}</span>
        <el-link v-if="showDemoEntry" type="primary" :underline="false" @click="fillDemo">{{ demoLinkText }}</el-link>
      </div>
      <div v-if="ui.branding.login_tip" class="login-tip">{{ ui.branding.login_tip }}</div>
      <div v-if="ui.branding.footer_text" class="login-footer">{{ ui.branding.footer_text }}</div>
    </div>
  </div>
</template>

<style scoped>
.login-page { height: 100vh; display: grid; place-items: center; background: linear-gradient(135deg, #1e3a8a 0%, #2563eb 55%, #7c3aed 100%); }
.login-card { width: 400px; background: #fff; border-radius: 14px; padding: 36px; box-shadow: 0 24px 60px rgba(0,0,0,.22); }
.login-head { text-align: center; margin-bottom: 24px; }
.login-logo { width: 52px; height: 52px; margin: 0 auto 14px; border-radius: 12px; background: linear-gradient(135deg,#2563eb,#7c3aed); color:#fff; display:grid; place-items:center; font-weight:800; }
.login-head h1 { margin: 0 0 6px; font-size: 21px; }
.login-head p { margin: 0; color: var(--muted); font-size: 13px; }
.login-tip { margin-top: 14px; font-size: 12px; color: var(--muted); text-align: center; display: flex; gap: 8px; justify-content: center; align-items: center; }
.login-footer { margin-top: 8px; font-size: 11px; color: var(--muted); text-align: center; }
</style>
