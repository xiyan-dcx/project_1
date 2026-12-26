import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const entryHtml = readFileSync(new URL('../../index.html', import.meta.url), 'utf8')
const bootstrapScript = entryHtml.match(/<script>([\s\S]*?)<\/script>/)?.[1]

function createBrowserEnvironment(savedTheme: string | null = null, systemDark = false, storageBlocked = false) {
  const rootClasses = new Set<string>()
  const savedValues = new Map(savedTheme === null ? [] : [['oms-theme', savedTheme]])
  const systemListeners: Array<(event: { matches: boolean }) => void> = []
  const storageListeners: Array<(event: { key: string | null }) => void> = []
  const animationFrames: Array<FrameRequestCallback> = []
  const root = {
    classList: {
      contains: (name: string) => rootClasses.has(name),
      add: (name: string) => rootClasses.add(name),
      remove: (name: string) => rootClasses.delete(name),
      toggle: (name: string, enabled: boolean) => enabled ? rootClasses.add(name) : rootClasses.delete(name),
    },
  }
  const media = {
    matches: systemDark,
    addEventListener: vi.fn((_name: string, callback: (event: { matches: boolean }) => void) => systemListeners.push(callback)),
    removeEventListener: vi.fn(),
  }
  const storage = {
    getItem: vi.fn((name: string) => {
      if (storageBlocked) throw new Error('Storage blocked')
      return savedValues.get(name) ?? null
    }),
    setItem: vi.fn((name: string, value: string) => {
      if (storageBlocked) throw new Error('Storage blocked')
      savedValues.set(name, value)
    }),
  }
  const browserWindow = {
    matchMedia: vi.fn(() => media),
    addEventListener: vi.fn((_name: string, callback: (event: { key: string | null }) => void) => storageListeners.push(callback)),
    removeEventListener: vi.fn(),
  }
  const browserDocument = { documentElement: root }
  vi.stubGlobal('window', browserWindow)
  vi.stubGlobal('document', browserDocument)
  vi.stubGlobal('localStorage', storage)
  vi.stubGlobal('requestAnimationFrame', vi.fn((callback: FrameRequestCallback) => animationFrames.push(callback)))
  vi.stubGlobal('cancelAnimationFrame', vi.fn())

  return {
    rootClasses, savedValues, storage, animationFrames,
    runBootstrap() {
      if (!bootstrapScript) throw new Error('Expected inline theme bootstrap before application styles')
      runInNewContext(bootstrapScript, { window: browserWindow, document: browserDocument, localStorage: storage })
    },
    changeSystemAppearance(dark: boolean) {
      media.matches = dark
      systemListeners.forEach((listener) => listener({ matches: dark }))
    },
    changeSavedPreference(value: string | null) {
      if (value === null) savedValues.delete('oms-theme')
      else savedValues.set('oms-theme', value)
      storageListeners.forEach((listener) => listener({ key: 'oms-theme' }))
    },
  }
}

describe('theme preference and pre-render initialization', () => {
  beforeEach(() => vi.resetModules())
  afterEach(() => vi.unstubAllGlobals())

  it('applies system dark appearance before application startup and follows live system changes', async () => {
    const browser = createBrowserEnvironment(null, true)
    browser.runBootstrap()
    expect(browser.rootClasses.has('dark')).toBe(true)
    const theme = await import('./useTheme')
    expect(theme.isDark.value).toBe(true)
    browser.changeSystemAppearance(false)
    expect(theme.isDark.value).toBe(false)
    expect(browser.rootClasses.has('dark')).toBe(false)
    expect(browser.storage.setItem).not.toHaveBeenCalled()
  })

  it.each(['dark', 'light'])('honors saved %s before render and after startup over the system preference', async (savedTheme) => {
    const browser = createBrowserEnvironment(savedTheme, savedTheme !== 'dark')
    browser.runBootstrap()
    const theme = await import('./useTheme')
    expect(browser.rootClasses.has('dark')).toBe(savedTheme === 'dark')
    expect(theme.isDark.value).toBe(savedTheme === 'dark')
    browser.changeSystemAppearance(savedTheme !== 'dark')
    expect(theme.isDark.value).toBe(savedTheme === 'dark')
  })

  it('persists manual toggles immediately and suppresses transitions for two animation frames', async () => {
    const browser = createBrowserEnvironment()
    const theme = await import('./useTheme')
    theme.toggleTheme()
    expect(browser.savedValues.get('oms-theme')).toBe('dark')
    expect(browser.rootClasses.has('dark')).toBe(true)
    expect(browser.rootClasses.has('theme-switching')).toBe(true)
    browser.animationFrames.shift()?.(0)
    expect(browser.rootClasses.has('theme-switching')).toBe(true)
    browser.animationFrames.shift()?.(16)
    expect(browser.rootClasses.has('theme-switching')).toBe(false)
    theme.toggleTheme()
    expect(browser.savedValues.get('oms-theme')).toBe('light')
    expect(browser.rootClasses.has('dark')).toBe(false)
  })

  it('returns to system following when the preference is removed and synchronizes other tabs', async () => {
    const browser = createBrowserEnvironment('light', true)
    const theme = await import('./useTheme')
    browser.changeSavedPreference(null)
    expect(theme.isDark.value).toBe(true)
    browser.changeSystemAppearance(false)
    expect(theme.isDark.value).toBe(false)
    browser.changeSavedPreference('dark')
    expect(theme.isDark.value).toBe(true)
  })

  it('notices same-tab storage removal on the next system appearance change', async () => {
    const browser = createBrowserEnvironment('light')
    const theme = await import('./useTheme')
    browser.savedValues.delete('oms-theme')
    browser.changeSystemAppearance(true)
    expect(theme.isDark.value).toBe(true)
  })

  it('keeps bootstrap, system following and manual toggles usable when storage is blocked', async () => {
    const browser = createBrowserEnvironment(null, true, true)
    expect(() => browser.runBootstrap()).not.toThrow()
    expect(browser.rootClasses.has('dark')).toBe(true)
    const theme = await import('./useTheme')
    browser.changeSystemAppearance(false)
    theme.toggleTheme()
    browser.changeSystemAppearance(false)
    expect(theme.isDark.value).toBe(true)
  })
})
