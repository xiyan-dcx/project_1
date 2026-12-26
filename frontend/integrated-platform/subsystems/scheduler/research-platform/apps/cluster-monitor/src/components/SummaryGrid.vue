<script setup lang="ts">
import { computed, type Component } from 'vue'
import {
  AlertTriangle,
  CircleCheck,
  CircleX,
  Clock3,
  Cpu,
  MemoryStick,
  RadioTower,
  Server,
} from 'lucide-vue-next'
import type { MonitorSummary } from '@/types/monitor'
import { formatNumber, formatPercent } from '@/utils/format'

const props = defineProps<{ summary: MonitorSummary }>()

interface Card {
  key: string
  label: string
  value: string
  detail: string
  icon: Component
  tone: 'neutral' | 'success' | 'warning' | 'danger' | 'info' | 'cpu' | 'memory'
}

const cards = computed<Card[]>(() => [
  {
    key: 'nodes',
    label: '集群节点',
    value: `${formatNumber(props.summary.readyNodes, 0)} / ${formatNumber(props.summary.totalNodes, 0)}`,
    detail: '就绪 / 总数',
    icon: Server,
    tone: 'info',
  },
  {
    key: 'running',
    label: '运行中 Pod',
    value: formatNumber(props.summary.runningPods, 0),
    detail: '当前运行对象',
    icon: CircleCheck,
    tone: 'success',
  },
  {
    key: 'pending',
    label: '等待中 Pod',
    value: formatNumber(props.summary.pendingPods, 0),
    detail: '当前 Pending',
    icon: Clock3,
    tone: (props.summary.pendingPods ?? 0) > 0 ? 'warning' : 'neutral',
  },
  {
    key: 'failed',
    label: '历史失败 Pod',
    value: formatNumber(props.summary.failedPods, 0),
    detail: '仍在 API 中',
    icon: CircleX,
    tone: (props.summary.failedPods ?? 0) > 0 ? 'danger' : 'neutral',
  },
  {
    key: 'pressure',
    label: '压力节点',
    value: formatNumber(props.summary.pressureNodes, 0),
    detail: '含状态未知',
    icon: AlertTriangle,
    tone: (props.summary.pressureNodes ?? 0) > 0 ? 'danger' : 'success',
  },
  {
    key: 'missing',
    label: '采集缺失',
    value: formatNumber(props.summary.missingCollectors, 0),
    detail: '缺少 node-exporter',
    icon: RadioTower,
    tone: (props.summary.missingCollectors ?? 0) > 0 ? 'warning' : 'success',
  },
  {
    key: 'cpu',
    label: 'CPU 申请率',
    value: formatPercent(props.summary.cpuRequestPercent),
    detail: 'Requests / Allocatable',
    icon: Cpu,
    tone: 'cpu',
  },
  {
    key: 'memory',
    label: '内存申请率',
    value: formatPercent(props.summary.memoryRequestPercent),
    detail: 'Requests / Allocatable',
    icon: MemoryStick,
    tone: 'memory',
  },
])
</script>

<template>
  <section class="sd-summary-grid" aria-label="集群指标摘要">
    <article
      v-for="card in cards"
      :key="card.key"
      class="sd-summary-card"
      :data-tone="card.tone"
    >
      <div class="sd-summary-card-heading">
        <span>{{ card.label }}</span>
        <component :is="card.icon" :size="16" aria-hidden="true" />
      </div>
      <strong class="sd-summary-value">{{ card.value }}</strong>
      <span class="sd-summary-detail">{{ card.detail }}</span>
    </article>
  </section>
</template>
