<script setup lang="ts">
import { Activity, RefreshCw, RotateCcw } from 'lucide-vue-next'
import { SdBadge, SdButton } from '@research/ui'
import type { MonitorFilters, MonitorMeta, MonitorRange, RefreshInterval } from '@/types/monitor'
import { formatUpdatedAt } from '@/utils/format'

const props = defineProps<{
  filters: MonitorFilters
  knownNodes: string[]
  knownNamespaces: string[]
  connected: boolean
  stale: boolean
  loading: boolean
  hasFilters: boolean
  meta: MonitorMeta | null
  lastUpdated: number | null
}>()

const emit = defineEmits<{
  refresh: []
  range: [value: MonitorRange]
  refreshInterval: [value: RefreshInterval]
  node: [value: string]
  namespace: [value: string]
  reset: []
}>()

const ranges: MonitorRange[] = ['15m', '1h', '6h', '24h', '7d']
const rangeLabels: Record<MonitorRange, string> = {
  '15m': '15 分',
  '1h': '1 时',
  '6h': '6 时',
  '24h': '24 时',
  '7d': '7 天',
}
const refreshOptions: RefreshInterval[] = [0, 10, 30, 60]

function handleRefresh(event: Event) {
  emit('refreshInterval', Number((event.target as HTMLSelectElement).value) as RefreshInterval)
}
</script>

<template>
  <header class="sd-monitor-header">
    <div class="sd-monitor-heading">
      <div class="sd-monitor-identity">
        <span class="sd-icon-box" aria-hidden="true"><Activity :size="18" /></span>
        <div>
          <p class="sd-eyebrow">PROMETHEUS · KUBERNETES</p>
          <h1 class="sd-page-title">Kubernetes 集群监控</h1>
        </div>
      </div>
      <p class="sd-subtitle">
        节点健康、资源使用与工作负载趋势 ·
        <span v-if="meta">步长 {{ meta.stepSeconds }} 秒</span>
        <span v-else>等待首次同步</span>
      </p>
    </div>

    <div class="sd-monitor-status">
      <SdBadge :tone="stale ? 'warning' : connected ? 'success' : 'danger'" role="status">
        {{ stale ? '显示缓存数据' : connected ? 'Prometheus 已连接' : 'Prometheus 未连接' }}
      </SdBadge>
      <span class="sd-caption">更新于 {{ formatUpdatedAt(lastUpdated) }}</span>
      <SdButton variant="secondary" size="sm" :disabled="loading" aria-label="刷新监控数据" @click="emit('refresh')">
        <RefreshCw :size="14" :class="{ 'sd-spin': loading }" aria-hidden="true" />
        刷新
      </SdButton>
    </div>

    <div class="sd-monitor-toolbar" data-visual-region="monitor-filters">
      <div class="sd-range-group" role="group" aria-label="时间范围">
        <button
          v-for="range in ranges"
          :key="range"
          type="button"
          class="sd-range-button"
          :aria-pressed="filters.range === range"
          :data-active="filters.range === range"
          @click="emit('range', range)"
        >
          {{ rangeLabels[range] }}
        </button>
      </div>

      <label class="sd-filter-field">
        <span>自动刷新</span>
        <select class="sd-filter-input" :value="filters.refresh" @change="handleRefresh">
          <option v-for="value in refreshOptions" :key="value" :value="value">
            {{ value === 0 ? '关闭' : `${value} 秒` }}
          </option>
        </select>
      </label>

      <label class="sd-filter-field">
        <span>节点</span>
        <select class="sd-filter-input" :value="filters.node" @change="emit('node', ($event.target as HTMLSelectElement).value)">
          <option value="">全部节点</option>
          <option v-for="node in knownNodes" :key="node" :value="node">{{ node }}</option>
        </select>
      </label>

      <label class="sd-filter-field">
        <span>命名空间</span>
        <select class="sd-filter-field-wide sd-filter-input" :value="filters.namespace" @change="emit('namespace', ($event.target as HTMLSelectElement).value)">
          <option value="">全部命名空间</option>
          <option v-for="namespace in knownNamespaces" :key="namespace" :value="namespace">{{ namespace }}</option>
        </select>
      </label>

      <SdButton variant="ghost" size="sm" :disabled="!hasFilters" @click="emit('reset')">
        <RotateCcw :size="14" aria-hidden="true" />
        清除筛选
      </SdButton>
    </div>
  </header>
</template>
