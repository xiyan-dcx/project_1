import { MONITOR_API_PATH } from '@research/config/system_config'
import type { MonitorDashboard, MonitorFilters } from '@/types/monitor'

const API_BASE = (import.meta.env.VITE_MONITOR_API_BASE as string | undefined) || MONITOR_API_PATH

export function getMonitorApiPath() {
  return API_BASE
}

export async function fetchMonitorDashboard(
  filters: MonitorFilters,
  signal?: AbortSignal,
): Promise<MonitorDashboard> {
  const params = new URLSearchParams({
    range: filters.range,
    end: String(Math.floor(Date.now() / 1000)),
  })
  if (filters.node) params.set('node', filters.node)
  if (filters.namespace) params.set('namespace', filters.namespace)
  if (filters.pod) params.set('pod', filters.pod)

  const response = await fetch(
    `${API_BASE.replace(/\/$/, '')}/dashboard?${params.toString()}`,
    {
      cache: 'no-store',
      signal,
      headers: { Accept: 'application/json' },
    },
  )

  if (!response.ok) {
    const detail = await response.text()
    throw new Error(detail || `监控数据请求失败：HTTP ${response.status}`)
  }

  return response.json() as Promise<MonitorDashboard>
}
