import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
const localPath = (relative: string) => decodeURIComponent(new URL(relative, import.meta.url).pathname).replace(/^\/(?=[A-Za-z]:)/, '')

export default defineConfig({
  plugins: [vue()],
  base: './',
  server: {
    watch: { ignored: ['**/.vs/**'] },
    fs: { allow: [localPath('.'), localPath('../node_modules')] },
  },
})
