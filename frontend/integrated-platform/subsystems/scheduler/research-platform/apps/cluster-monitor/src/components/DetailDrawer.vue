<script setup lang="ts">
import { defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { X } from 'lucide-vue-next'
import { SdBadge, SdButton } from '@research/ui'
import type { MonitorDetail } from '@/types/monitor'
import {
  formatBytes,
  formatCores,
  formatDuration,
  formatNumber,
  formatPercent,
  formatPressure,
} from '@/utils/format'

const MonitorChart = defineAsyncComponent(() => import('@/components/MonitorChart.vue'))
const props = defineProps<{ detail: MonitorDetail | null }>()
const emit = defineEmits<{ close: [] }>()
const drawerElement = ref<HTMLElement | null>(null)

function handleEscape(event: KeyboardEvent) {
  if (event.key === 'Escape') emit('close')
}

onMounted(() => document.addEventListener('keydown', handleEscape))
watch(() => props.detail, async (detail) => {
  document.body.style.overflow = detail ? 'hidden' : ''
  if (detail) {
    await nextTick()
    drawerElement.value?.focus()
  }
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', handleEscape)
  document.body.style.overflow = ''
})
</script>

<template>
  <Teleport to="body">
    <Transition name="sd-drawer">
      <div v-if="detail" class="sd-root sd-drawer-layer" @click.self="emit('close')">
        <aside
          ref="drawerElement"
          class="sd-detail-drawer"
          role="dialog"
          aria-modal="true"
          aria-labelledby="sd-detail-title"
          tabindex="-1"
        >
          <header class="sd-drawer-header">
            <div>
              <p class="sd-eyebrow">
                {{ detail.kind === 'pod' ? 'POD DETAIL' : detail.kind === 'node' ? 'NODE DETAIL' : 'NAMESPACE DETAIL' }}
              </p>
              <h2 id="sd-detail-title" class="sd-drawer-title">
                <template v-if="detail.kind === 'pod'">{{ detail.pod }}</template>
                <template v-else-if="detail.kind === 'node'">{{ detail.node }}</template>
                <template v-else>{{ detail.namespace }}</template>
              </h2>
            </div>
            <SdButton variant="ghost" size="icon" aria-label="关闭详情" @click="emit('close')">
              <X :size="18" aria-hidden="true" />
            </SdButton>
          </header>

          <div v-if="detail.kind === 'pod'" class="sd-drawer-content">
            <div class="sd-detail-meta">
              <SdBadge tone="info">{{ detail.namespace }}</SdBadge>
              <SdBadge>{{ detail.node || '节点未采集' }}</SdBadge>
              <SdBadge>重启 {{ formatNumber(detail.restarts, 0) }}</SdBadge>
              <SdBadge>运行 {{ formatDuration(detail.ageSeconds) }}</SdBadge>
            </div>
            <div class="sd-detail-metrics">
              <div><span>CPU 使用</span><strong>{{ formatCores(detail.cpuCores) }}</strong></div>
              <div><span>CPU 申请 / 上限</span><strong>{{ formatCores(detail.cpuRequestCores) }} / {{ formatCores(detail.cpuLimitCores) }}</strong></div>
              <div><span>WSS 内存</span><strong>{{ formatBytes(detail.memoryWorkingSetBytes) }}</strong></div>
              <div><span>RSS 内存</span><strong>{{ formatBytes(detail.memoryRssBytes) }}</strong></div>
              <div><span>内存申请 / 上限</span><strong>{{ formatBytes(detail.memoryRequestBytes) }} / {{ formatBytes(detail.memoryLimitBytes) }}</strong></div>
            </div>
            <MonitorChart title="CPU 使用" :series="detail.series.cpu ?? []" value-kind="cores" :height="210" />
            <MonitorChart title="内存工作集与 RSS" :series="detail.series.memory ?? []" value-kind="bytes" :height="210" />
            <MonitorChart title="网络吞吐" :series="detail.series.network ?? []" value-kind="bits" :height="210" />
          </div>

          <div v-else-if="detail.kind === 'node'" class="sd-drawer-content">
            <template v-if="detail.metrics">
              <div class="sd-detail-meta">
                <SdBadge :tone="detail.metrics.ready === true ? 'success' : 'danger'">
                  {{ detail.metrics.ready === true ? 'Ready' : detail.metrics.ready === false ? 'NotReady' : '状态未采集' }}
                </SdBadge>
                <SdBadge
                  v-for="condition in detail.metrics.pressureConditions"
                  :key="condition"
                  tone="warning"
                >
                  {{ formatPressure(condition) }}
                </SdBadge>
              </div>
              <div class="sd-detail-metrics">
                <div><span>CPU</span><strong>{{ formatPercent(detail.metrics.cpuUsagePercent) }}</strong></div>
                <div><span>内存</span><strong>{{ formatPercent(detail.metrics.memoryUsagePercent) }}</strong></div>
                <div><span>硬盘</span><strong>{{ formatPercent(detail.metrics.rootDiskUsedPercent) }}</strong></div>
                <div><span>硬盘可用</span><strong>{{ formatBytes(detail.metrics.rootDiskAvailableBytes) }}</strong></div>
                <div><span>运行 Pod</span><strong>{{ formatNumber(detail.metrics.runningPods, 0) }}</strong></div>
                <div><span>CPU 申请 / 上限</span><strong>{{ formatCores(detail.metrics.cpuRequestsCores) }} / {{ formatCores(detail.metrics.cpuLimitsCores) }}</strong></div>
                <div><span>内存申请 / 上限</span><strong>{{ formatBytes(detail.metrics.memoryRequestsBytes) }} / {{ formatBytes(detail.metrics.memoryLimitsBytes) }}</strong></div>
              </div>
            </template>
            <p v-else class="sd-caption">Prometheus 中没有该节点的状态数据。</p>
          </div>

          <div v-else class="sd-drawer-content">
            <template v-if="detail.metrics">
              <div class="sd-detail-metrics">
                <div><span>Pod</span><strong>{{ formatNumber(detail.metrics.pods, 0) }}</strong></div>
                <div><span>服务</span><strong>{{ formatNumber(detail.metrics.services, 0) }}</strong></div>
                <div><span>工作负载</span><strong>{{ formatNumber(detail.metrics.workloads, 0) }}</strong></div>
                <div><span>ConfigMap</span><strong>{{ formatNumber(detail.metrics.configMaps, 0) }}</strong></div>
                <div><span>Secret</span><strong>{{ formatNumber(detail.metrics.secrets, 0) }}</strong></div>
              </div>
            </template>
            <p v-else class="sd-caption">Prometheus 中没有该命名空间的资源统计。</p>
          </div>
        </aside>
      </div>
    </Transition>
  </Teleport>
</template>
