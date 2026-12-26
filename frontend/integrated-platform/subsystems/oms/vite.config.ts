import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'
import { ENGINE_PORT, ENGINE_TARGET, normalizeBasePath } from './system_config.ts'

// Vite's root also contains Python code and data; only frontend modules are public.
function restrictDevelopmentFiles(base: string): Plugin {
  return {
    name: 'oms-frontend-files-only',
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        let pathname: string
        try { pathname = decodeURIComponent(new URL(request.url ?? '/', 'http://localhost').pathname) }
        catch { response.statusCode = 400; response.end(); return }
        if (base !== '/' && pathname.startsWith(base)) pathname = `/${pathname.slice(base.length)}`
        const navigation = /^\/(?:overview|diagnosis(?:\/[^/]+)?|events|settings|diagnosis_viewer\.html)?\/?$/.test(pathname)
        const module = /^\/(?:src\/|node_modules\/\.vite\/|@vite\/|@id\/)/.test(pathname)
        const dependencyStylesheet = [
          '/node_modules/element-plus/dist/index.css',
          '/node_modules/element-plus/theme-chalk/dark/css-vars.css',
        ].includes(pathname)
        const proxy = pathname.startsWith('/api/') || pathname.startsWith('/experiments/output/')
        const entry = ['/', '/index.html', '/system_config.ts'].includes(pathname)
        const icon = /^\/(?:favicon\.(?:ico|svg)|assets\/apple-touch-icon\.png)$/.test(pathname)
        if (pathname.includes('..') || pathname.includes('\\') || !(navigation || module || dependencyStylesheet || proxy || entry || icon)) {
          response.statusCode = 404
          response.end('Not found')
          return
        }
        next()
      })
    },
  }
}

export default defineConfig(({ mode }) => {
  // Read only OMS_* values here; never expose backend credentials to the browser.
  const environment = loadEnv(mode, process.cwd(), 'OMS_')
  const base = normalizeBasePath(process.env.OMS_BASE_PATH ?? environment.OMS_BASE_PATH ?? '/')
  const target = process.env.OMS_ENGINE_URL ?? environment.OMS_ENGINE_URL ?? `http://${ENGINE_TARGET}:${ENGINE_PORT}`
  return {
    base,
    plugins: [restrictDevelopmentFiles(base), vue()],
    resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
    server: {
      host: '0.0.0.0', port: 3000, strictPort: true,
      fs: { strict: true, deny: ['.env', '.env.*', '**/*.py', '**/*.pyc', '**/*.pem', '**/config.json', '**/.venv/**', '**/data/**', '**/experiments/**', '**/docs/**'] },
      proxy: {
        '/api': { target, changeOrigin: true },
        '/experiments/output': { target, changeOrigin: true },
      },
    },
    build: { outDir: 'dist' },
  }
})
