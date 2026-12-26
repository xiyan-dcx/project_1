import { fileURLToPath, URL } from 'node:url'
import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import {
  ENGINE_PORT,
  ENGINE_TARGET,
  MONITOR_API_PATH,
  MONITOR_DISPLAY_BASE_PATH,
} from '@research/config/system_config'

export default defineConfig(({ mode }) => ({
  base: process.env.VITE_BASE_PATH ?? (mode === 'production' ? MONITOR_DISPLAY_BASE_PATH : '/'),
  plugins: [vue(), {
    name: 'public-sans-license',
    apply: 'build',
    generateBundle() {
      this.emitFile({
        type: 'asset',
        fileName: 'assets/PublicSans-OFL.txt',
        source: readFileSync(new URL('../../packages/styles/fonts/OFL.txt', import.meta.url), 'utf8'),
      })
    },
  }],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5175,
    proxy: {
      [MONITOR_API_PATH]: {
        target: `http://${ENGINE_TARGET}:${ENGINE_PORT}`,
        changeOrigin: true,
        timeout: 0,
        proxyTimeout: 0,
      },
    },
  },
}))
