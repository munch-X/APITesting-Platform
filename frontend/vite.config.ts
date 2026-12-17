import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'node:path'
import os from 'node:os'

// 默认只放行 localhost 与本机全部网卡 IP；不用 allowedHosts:true 全放开，
// 避免任意 Host 头（DNS rebinding 攻击本地 dev server）都命中 Vite。
function localHosts(): string[] {
  const hosts = ['localhost', '127.0.0.1', '.localhost']
  for (const list of Object.values(os.networkInterfaces())) {
    for (const item of list || []) {
      if (item.address && !item.internal) hosts.push(item.address)
    }
  }
  return [...new Set(hosts)]
}

export default defineConfig({
  plugins: [vue()],
  resolve: { alias: { '@': path.resolve(__dirname, 'src') } },
  server: {
    host: '0.0.0.0',
    port: 5173,
    // 本机 IP / 局域网访问默认放行，但拒绝任意自定义 Host（防 DNS rebinding）。
    // 需要用自定义域名时设置 VITE_ALLOWED_HOSTS=a.com,b.com 指定白名单。
    allowedHosts: process.env.VITE_ALLOWED_HOSTS
      ? process.env.VITE_ALLOWED_HOSTS.split(',').map((h) => h.trim()).filter(Boolean)
      : localHosts(),
    proxy: {
      // 后端默认端口 18000（本机 8000 已被其它服务占用）。
      // 如需改动，启动时用 VITE_API_TARGET=http://127.0.0.1:<端口> npm run dev
      '/api': { target: process.env.VITE_API_TARGET || 'http://127.0.0.1:18000', changeOrigin: true },
      '/health': { target: process.env.VITE_API_TARGET || 'http://127.0.0.1:18000', changeOrigin: true },
    },
  },
  build: { outDir: 'dist', chunkSizeWarningLimit: 1500 },
})
