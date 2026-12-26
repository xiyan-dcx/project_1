/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  readonly VITE_MONITOR_DEFAULT_MODE?: 'demo' | 'live'
  readonly VITE_MONITOR_LIVE_ENABLED?: 'true' | 'false'
  readonly VITE_DEMO_ONLY?: 'true' | 'false'
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
