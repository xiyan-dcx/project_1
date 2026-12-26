<script setup lang="ts">
import { Server } from 'lucide-vue-next'
import { SdBadge, SdEmptyState, SdPanel } from '@research/ui'
import type { MonitorNode } from '@/types/monitor'
import {
  formatBytes,
  formatCores,
  formatNumber,
  formatPercent,
  formatPressure,
} from '@/utils/format'

defineProps<{
  nodes: MonitorNode[]
  selectedNode: string
}>()

defineEmits<{
  select: [node: string]
}>()

function width(value: number | null) {
  return value === null ? 0 : Math.min(100, Math.max(0, value))
}
</script>

<template>
  <SdPanel class="sd-node-health-panel" body-class="sd-node-health-body">
    <template #title>节点健康与资源使用</template>
    <template #description>整机实际用量包含系统进程；申请量和上限来自容器配置</template>
    <template #actions><SdBadge>{{ nodes.length }} 个节点</SdBadge></template>

    <SdEmptyState v-if="nodes.length === 0" title="暂无节点数据" description="Prometheus 尚未返回节点状态">
      <template #icon><Server :size="18" /></template>
    </SdEmptyState>

    <div v-else class="sd-table-scroll sd-node-health-scroll">
      <table class="sd-data-table sd-node-health-table">
        <thead>
          <tr>
            <th>节点</th>
            <th>状态</th>
            <th>CPU</th>
            <th>内存</th>
            <th>硬盘</th>
            <th>CPU 配置</th>
            <th>内存配置</th>
            <th class="sd-table-heading-number">运行 Pod</th>
            <th>采集</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="node in nodes"
            :key="node.name"
            :data-selected="selectedNode === node.name"
          >
            <td>
              <button
                type="button"
                class="sd-node-link"
                :aria-pressed="selectedNode === node.name"
                :title="`筛选节点 ${node.name}`"
                @click="$emit('select', node.name)"
              >
                <Server :size="14" aria-hidden="true" />
                <span>{{ node.name }}</span>
              </button>
            </td>
            <td>
              <div class="sd-status-stack">
                <SdBadge :tone="node.ready === true ? 'success' : node.ready === false ? 'danger' : 'neutral'">
                  {{ node.ready === true ? 'Ready' : node.ready === false ? 'NotReady' : '未采集' }}
                </SdBadge>
                <SdBadge
                  v-for="condition in node.pressureConditions"
                  :key="condition"
                  tone="warning"
                >
                  {{ formatPressure(condition) }}
                </SdBadge>
              </div>
            </td>
            <td class="sd-resource-cell">
              <span class="sd-table-value">{{ formatPercent(node.cpuUsagePercent) }}</span>
              <span class="sd-caption">{{ formatCores(node.cpuUsageCores) }}</span>
              <div class="sd-progress" role="progressbar" :aria-label="`${node.name} CPU 使用率`" :aria-valuenow="width(node.cpuUsagePercent)" aria-valuemin="0" aria-valuemax="100">
                <div class="sd-progress-fill" data-metric="cpu" :style="{ width: `${width(node.cpuUsagePercent)}%` }" />
              </div>
            </td>
            <td class="sd-resource-cell">
              <span class="sd-table-value">{{ formatPercent(node.memoryUsagePercent) }}</span>
              <span class="sd-caption">{{ formatBytes(node.memoryUsageBytes) }}</span>
              <div class="sd-progress" role="progressbar" :aria-label="`${node.name} 内存使用率`" :aria-valuenow="width(node.memoryUsagePercent)" aria-valuemin="0" aria-valuemax="100">
                <div class="sd-progress-fill" data-metric="memory" :style="{ width: `${width(node.memoryUsagePercent)}%` }" />
              </div>
            </td>
            <td class="sd-resource-cell">
              <span class="sd-table-value">{{ formatPercent(node.rootDiskUsedPercent) }}</span>
              <span class="sd-caption">可用 {{ formatBytes(node.rootDiskAvailableBytes) }}</span>
              <div class="sd-progress" role="progressbar" :aria-label="`${node.name} 硬盘使用率`" :aria-valuenow="width(node.rootDiskUsedPercent)" aria-valuemin="0" aria-valuemax="100">
                <div class="sd-progress-fill" data-metric="disk" :style="{ width: `${width(node.rootDiskUsedPercent)}%` }" />
              </div>
            </td>
            <td class="sd-resource-cell">
              <span class="sd-caption">申请 {{ formatCores(node.cpuRequestsCores) }}</span>
              <span class="sd-caption">上限 {{ formatCores(node.cpuLimitsCores) }}</span>
            </td>
            <td class="sd-resource-cell">
              <span class="sd-caption">申请 {{ formatBytes(node.memoryRequestsBytes) }}</span>
              <span class="sd-caption">上限 {{ formatBytes(node.memoryLimitsBytes) }}</span>
            </td>
            <td class="sd-table-number">{{ formatNumber(node.runningPods, 0) }}</td>
            <td>
              <SdBadge :tone="node.collectorUp === true ? 'success' : node.collectorUp === false ? 'warning' : 'neutral'">
                {{ node.collectorUp === true ? '正常' : node.collectorUp === false ? '缺失' : '未知' }}
              </SdBadge>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </SdPanel>
</template>
