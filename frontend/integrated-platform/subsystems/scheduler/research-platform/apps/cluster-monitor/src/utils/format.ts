export function formatNumber(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '未采集'
  return new Intl.NumberFormat('zh-CN', { maximumFractionDigits: digits }).format(value)
}

export function formatPercent(value: number | null | undefined): string {
  return value === null || value === undefined || !Number.isFinite(value)
    ? '未采集'
    : `${formatNumber(value)}%`
}

export function formatCores(value: number | null | undefined): string {
  return value === null || value === undefined || !Number.isFinite(value)
    ? '未采集'
    : `${formatNumber(value, 3)}c`
}

export function formatBytes(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '未采集'
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB']
  let displayed = Math.max(0, value)
  let index = 0
  while (displayed >= 1024 && index < units.length - 1) {
    displayed /= 1024
    index += 1
  }
  return `${formatNumber(displayed, displayed < 10 && index > 0 ? 2 : 1)} ${units[index]}`
}

export function formatBits(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '未采集'
  const units = ['bps', 'Kbps', 'Mbps', 'Gbps']
  let displayed = Math.max(0, value)
  let index = 0
  while (displayed >= 1000 && index < units.length - 1) {
    displayed /= 1000
    index += 1
  }
  return `${formatNumber(displayed, 2)} ${units[index]}`
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '未采集'
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  if (days) return `${days} 天 ${hours} 小时`
  if (hours) return `${hours} 小时 ${minutes} 分`
  return `${minutes} 分钟`
}

export function formatUpdatedAt(value: number | null): string {
  if (!value) return '等待首次刷新'
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(new Date(value))
}

export function formatPressure(condition: string): string {
  return ({
    DiskPressure: '磁盘压力',
    MemoryPressure: '内存压力',
    PIDPressure: '进程压力',
    NetworkUnavailable: '网络异常',
  } as Record<string, string>)[condition] ?? condition
}
