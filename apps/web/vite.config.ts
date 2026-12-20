import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const backendTarget = process.env.VITE_BACKEND_TARGET || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api/rag': { target: 'http://127.0.0.1:9030', changeOrigin: true, timeout: 300000 },
      '/api/ai/voice': { target: 'ws://127.0.0.1:8010', ws: true },
      '/api/ai': { target: 'http://127.0.0.1:8010', changeOrigin: true, timeout: 300000 },
      '/api': { target: backendTarget, changeOrigin: true },
      '/ws': { target: backendTarget, ws: true },
    },
  },
})
