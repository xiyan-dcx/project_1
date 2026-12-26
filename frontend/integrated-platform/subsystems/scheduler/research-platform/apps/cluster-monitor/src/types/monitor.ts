export type MonitorRange = '15m' | '1h' | '6h' | '24h' | '7d'
export type RefreshInterval = 0 | 10 | 30 | 60

export interface MonitorPoint {
  timestamp: number
  value: number | null
}

export interface MonitorSeries {
  name: string
  labels: Record<string, string>
  points: MonitorPoint[]
}

export interface MonitorMeta {
  generatedAt: number
  range: MonitorRange
  stepSeconds: number
  stale: boolean
  warnings: string[]
}

export interface MonitorSummary {
  totalNodes: number | null
  readyNodes: number | null
  runningPods: number | null
  pendingPods: number | null
  failedPods: number | null
  pressureNodes: number | null
  missingCollectors: number | null
  cpuRequestPercent: number | null
  memoryRequestPercent: number | null
}

export interface MonitorNode {
  name: string
  ready: boolean | null
  pressureConditions: string[]
  cpuUsagePercent: number | null
  memoryUsagePercent: number | null
  rootDiskUsedPercent: number | null
  rootDiskAvailableBytes: number | null
  runningPods: number | null
  cpuUsageCores: number | null
  cpuRequestsCores: number | null
  cpuLimitsCores: number | null
  memoryUsageBytes: number | null
  memoryRequestsBytes: number | null
  memoryLimitsBytes: number | null
  collectorUp: boolean | null
}

export interface NamespaceResourceRow {
  namespace: string
  pods: number | null
  services: number | null
  workloads: number | null
  configMaps: number | null
  secrets: number | null
}

export interface TopPodRow {
  namespace: string
  pod: string
  node: string
  cpuCores: number | null
}

export interface MonitorDetailBase {
  kind: 'pod' | 'node' | 'namespace'
}

export interface PodDetail extends MonitorDetailBase {
  kind: 'pod'
  namespace: string
  pod: string
  node: string
  cpuCores: number | null
  memoryWorkingSetBytes: number | null
  memoryRssBytes: number | null
  cpuRequestCores: number | null
  cpuLimitCores: number | null
  memoryRequestBytes: number | null
  memoryLimitBytes: number | null
  restarts: number | null
  ageSeconds: number | null
  series: Record<string, MonitorSeries[]>
}

export interface NodeDetail extends MonitorDetailBase {
  kind: 'node'
  node: string
  metrics: MonitorNode | null
}

export interface NamespaceDetail extends MonitorDetailBase {
  kind: 'namespace'
  namespace: string
  metrics: NamespaceResourceRow | null
}

export type MonitorDetail = PodDetail | NodeDetail | NamespaceDetail

export interface MonitorDashboard {
  meta: MonitorMeta
  summary: MonitorSummary
  nodes: MonitorNode[]
  trends: {
    nodeCpu: MonitorSeries[]
    nodeMemory: MonitorSeries[]
    rootDiskAvailable: MonitorSeries[]
    podNetwork: MonitorSeries[]
    namespaceCpu: MonitorSeries[]
    namespaceMemory: MonitorSeries[]
    podPhases: MonitorSeries[]
  }
  namespaces: NamespaceResourceRow[]
  topPods: TopPodRow[]
  detail: MonitorDetail | null
}

export interface MonitorFilters {
  range: MonitorRange
  node: string
  namespace: string
  pod: string
  refresh: RefreshInterval
}
