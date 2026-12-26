import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { fetchMonitorDashboard } from '@/api/monitor'
import type {
  MonitorDashboard,
  MonitorFilters,
  MonitorRange,
  RefreshInterval,
} from '@/types/monitor'

const ranges: MonitorRange[] = ['15m', '1h', '6h', '24h', '7d']
const refreshValues: RefreshInterval[] = [0, 10, 30, 60]

function initialFilters(): MonitorFilters {
  const params = new URLSearchParams(window.location.search)
  const range = params.get('range') as MonitorRange | null
  const refresh = Number(params.get('refresh') ?? 10) as RefreshInterval
  return {
    range: range && ranges.includes(range) ? range : '1h',
    refresh: refreshValues.includes(refresh) ? refresh : 10,
    node: params.get('node') ?? '',
    namespace: params.get('namespace') ?? '',
    pod: params.get('pod') ?? '',
  }
}

export function useMonitorDashboard() {
  const filters = reactive<MonitorFilters>(initialFilters())
  const dashboard = ref<MonitorDashboard | null>(null)
  const loading = ref(true)
  const refreshing = ref(false)
  const error = ref('')
  const knownNodes = ref<string[]>([])
  const knownNamespaces = ref<string[]>([])
  const lastUpdated = ref<number | null>(null)
  let controller: AbortController | null = null
  let requestSequence = 0
  let timer: ReturnType<typeof setInterval> | null = null
  let restoringHistory = false

  const connected = computed(() => Boolean(dashboard.value) && !error.value)
  const stale = computed(() => dashboard.value?.meta.stale ?? false)
  const warnings = computed(() => dashboard.value?.meta.warnings ?? [])
  const hasFilters = computed(() => Boolean(filters.node || filters.namespace || filters.pod))

  function persistFilters(mode: 'push' | 'replace' = 'push') {
    const params = new URLSearchParams()
    if (filters.range !== '1h') params.set('range', filters.range)
    if (filters.refresh !== 10) params.set('refresh', String(filters.refresh))
    if (filters.node) params.set('node', filters.node)
    if (filters.namespace) params.set('namespace', filters.namespace)
    if (filters.pod) params.set('pod', filters.pod)
    const query = params.toString()
    const nextUrl = `${window.location.pathname}${query ? `?${query}` : ''}`
    if (`${window.location.pathname}${window.location.search}` === nextUrl) return
    history[mode === 'push' ? 'pushState' : 'replaceState'](null, '', nextUrl)
  }

  function mergeOptions(data: MonitorDashboard) {
    if (!filters.node) {
      knownNodes.value = [...new Set([...knownNodes.value, ...data.nodes.map((node) => node.name)])].sort()
    } else if (data.nodes[0] && !knownNodes.value.includes(data.nodes[0].name)) {
      knownNodes.value = [...knownNodes.value, data.nodes[0].name].sort()
    }
    if (!filters.namespace) {
      knownNamespaces.value = [
        ...new Set([...knownNamespaces.value, ...data.namespaces.map((row) => row.namespace)]),
      ].sort()
    }
  }

  async function refresh() {
    const sequence = ++requestSequence
    controller?.abort()
    controller = new AbortController()
    if (!dashboard.value) loading.value = true
    refreshing.value = true
    error.value = ''

    try {
      const data = await fetchMonitorDashboard(filters, controller.signal)
      if (sequence !== requestSequence) return
      dashboard.value = data
      lastUpdated.value = data.meta.generatedAt
      mergeOptions(data)
    } catch (cause) {
      if (controller.signal.aborted || sequence !== requestSequence) return
      error.value = cause instanceof Error ? cause.message : '监控数据请求失败'
    } finally {
      if (sequence === requestSequence) {
        loading.value = false
        refreshing.value = false
      }
    }
  }

  function configureTimer() {
    if (timer) clearInterval(timer)
    timer = null
    if (filters.refresh > 0 && document.visibilityState === 'visible') {
      timer = setInterval(() => void refresh(), filters.refresh * 1000)
    }
  }

  function selectRange(range: MonitorRange) {
    filters.range = range
  }

  function setNode(node: string) {
    filters.node = filters.node === node ? '' : node
    filters.pod = ''
  }

  function setNamespace(namespace: string) {
    filters.namespace = filters.namespace === namespace ? '' : namespace
    filters.pod = ''
  }

  function openPod(namespace: string, pod: string) {
    filters.pod = `${namespace}/${pod}`
    filters.namespace = namespace
  }

  function closePod() {
    filters.pod = ''
  }

  function resetFilters() {
    filters.node = ''
    filters.namespace = ''
    filters.pod = ''
  }

  function setRefresh(value: RefreshInterval) {
    filters.refresh = value
  }

  function handleVisibility() {
    configureTimer()
    if (document.visibilityState === 'visible' && filters.refresh > 0) void refresh()
  }

  function handlePopState() {
    restoringHistory = true
    Object.assign(filters, initialFilters())
    void nextTick(() => {
      restoringHistory = false
    })
  }

  watch(
    () => [filters.range, filters.node, filters.namespace, filters.pod] as const,
    () => {
      if (!restoringHistory) persistFilters('push')
      void refresh()
    },
  )
  watch(() => filters.refresh, () => {
    if (!restoringHistory) persistFilters('replace')
    configureTimer()
  })

  onMounted(() => {
    document.addEventListener('visibilitychange', handleVisibility)
    window.addEventListener('popstate', handlePopState)
    configureTimer()
    void refresh()
  })

  onBeforeUnmount(() => {
    controller?.abort()
    if (timer) clearInterval(timer)
    document.removeEventListener('visibilitychange', handleVisibility)
    window.removeEventListener('popstate', handlePopState)
  })

  return {
    filters,
    dashboard,
    loading,
    refreshing,
    error,
    knownNodes,
    knownNamespaces,
    lastUpdated,
    connected,
    stale,
    warnings,
    hasFilters,
    refresh,
    selectRange,
    setRefresh,
    setNode,
    setNamespace,
    openPod,
    closePod,
    resetFilters,
  }
}
