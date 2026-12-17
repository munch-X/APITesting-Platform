<script setup lang="ts">
import { onMounted } from 'vue'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
// 界面文案从后端读取，登录页与布局共用同一份配置
onMounted(() => ui.loadBranding())
</script>

<template>
  <router-view />
</template>
