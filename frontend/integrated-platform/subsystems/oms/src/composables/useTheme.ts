import { readonly, ref, watch } from 'vue'

const THEME_STORAGE_KEY = 'oms-theme'
const systemAppearance = window.matchMedia('(prefers-color-scheme: dark)')
type ThemePreference = 'dark' | 'light' | null
let manualPreference: ThemePreference = null

function readSavedPreference(): ThemePreference {
  try {
    const savedPreference = localStorage.getItem(THEME_STORAGE_KEY)
    return savedPreference === 'dark' || savedPreference === 'light' ? savedPreference : null
  } catch {
    // Keep manual selection working even when browser storage is unavailable.
    return manualPreference
  }
}

manualPreference = readSavedPreference()
const darkAppearance = ref(manualPreference ? manualPreference === 'dark' : systemAppearance.matches)
export const isDark = readonly(darkAppearance)
let transitionFrame: number | undefined

function applyAppearance(dark: boolean): void {
  const root = document.documentElement
  if (root.classList.contains('dark') === dark) return
  if (transitionFrame !== undefined) cancelAnimationFrame(transitionFrame)
  root.classList.add('theme-switching')
  root.classList.toggle('dark', dark)
  transitionFrame = requestAnimationFrame(() => {
    transitionFrame = requestAnimationFrame(() => {
      root.classList.remove('theme-switching')
      transitionFrame = undefined
    })
  })
}

const stopAppearanceWatcher = watch(darkAppearance, applyAppearance, { flush: 'sync', immediate: true })

function followSystemAppearance(event: MediaQueryListEvent): void {
  manualPreference = readSavedPreference()
  if (!manualPreference) darkAppearance.value = event.matches
}

function synchronizeSavedPreference(event: StorageEvent): void {
  if (event.key !== THEME_STORAGE_KEY && event.key !== null) return
  manualPreference = readSavedPreference()
  darkAppearance.value = manualPreference ? manualPreference === 'dark' : systemAppearance.matches
}

systemAppearance.addEventListener('change', followSystemAppearance)
window.addEventListener('storage', synchronizeSavedPreference)

export function toggleTheme(): void {
  manualPreference = darkAppearance.value ? 'light' : 'dark'
  try { localStorage.setItem(THEME_STORAGE_KEY, manualPreference) } catch { /* In-memory preference still applies. */ }
  darkAppearance.value = manualPreference === 'dark'
}

export function useTheme() {
  return { isDark, toggleTheme }
}

if (import.meta.hot) {
  import.meta.hot.dispose(() => {
    stopAppearanceWatcher()
    systemAppearance.removeEventListener('change', followSystemAppearance)
    window.removeEventListener('storage', synchronizeSavedPreference)
    if (transitionFrame !== undefined) cancelAnimationFrame(transitionFrame)
    document.documentElement.classList.remove('theme-switching')
  })
}
