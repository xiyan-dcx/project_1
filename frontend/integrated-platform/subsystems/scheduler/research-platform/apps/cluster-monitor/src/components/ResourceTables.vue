<script setup lang="ts">
import { FolderKanban, Flame } from 'lucide-vue-next'
import { SdBadge, SdEmptyState, SdPanel } from '@research/ui'
import type { NamespaceResourceRow, TopPodRow } from '@/types/monitor'
import { formatCores, formatNumber } from '@/utils/format'

defineProps<{
  namespaces: NamespaceResourceRow[]
  topPods: TopPodRow[]
  selectedNamespace: string
}>()

defineEmits<{
  namespace: [value: string]
  pod: [namespace: string, pod: string]
}>()
</script>

<template>
  <div class="sd-resource-tables">
    <SdPanel class="sd-resource-table-panel" body-class="sd-resource-table-body">
      <template #title>命名空间资源</template>
      <template #description>缺失表示该命名空间没有对应对象，计数为 0</template>
      <template #actions><SdBadge>{{ namespaces.length }}</SdBadge></template>
      <SdEmptyState v-if="namespaces.length === 0" title="暂无命名空间数据">
        <template #icon><FolderKanban :size="18" /></template>
      </SdEmptyState>
      <div v-else class="sd-table-scroll">
        <table class="sd-data-table">
          <thead>
            <tr>
              <th>命名空间</th>
              <th class="sd-table-heading-number">Pod</th>
              <th class="sd-table-heading-number">服务</th>
              <th class="sd-table-heading-number">工作负载</th>
              <th class="sd-table-heading-number">ConfigMap</th>
              <th class="sd-table-heading-number">Secret</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in namespaces"
              :key="row.namespace"
              :data-selected="selectedNamespace === row.namespace"
            >
              <td>
                <button type="button" class="sd-row-link" @click="$emit('namespace', row.namespace)">
                  {{ row.namespace }}
                </button>
              </td>
              <td class="sd-table-number">{{ formatNumber(row.pods, 0) }}</td>
              <td class="sd-table-number">{{ formatNumber(row.services, 0) }}</td>
              <td class="sd-table-number">{{ formatNumber(row.workloads, 0) }}</td>
              <td class="sd-table-number">{{ formatNumber(row.configMaps, 0) }}</td>
              <td class="sd-table-number">{{ formatNumber(row.secrets, 0) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </SdPanel>

    <SdPanel class="sd-resource-table-panel" body-class="sd-resource-table-body">
      <template #title>CPU 用量最高的 8 个 Pod</template>
      <template #description>近两分钟速率；点击行查看容器、内存和网络明细</template>
      <template #actions><SdBadge>{{ topPods.length }}</SdBadge></template>
      <SdEmptyState v-if="topPods.length === 0" title="暂无可关联的 Pod 用量">
        <template #icon><Flame :size="18" /></template>
      </SdEmptyState>
      <div v-else class="sd-table-scroll">
        <table class="sd-data-table">
          <thead>
            <tr>
              <th>Pod</th>
              <th>命名空间</th>
              <th>节点</th>
              <th class="sd-table-heading-number">CPU</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="pod in topPods" :key="`${pod.namespace}/${pod.pod}`">
              <td>
                <button type="button" class="sd-row-link sd-mono" @click="$emit('pod', pod.namespace, pod.pod)">
                  {{ pod.pod }}
                </button>
              </td>
              <td class="sd-table-secondary">{{ pod.namespace }}</td>
              <td class="sd-table-secondary">{{ pod.node || '未采集' }}</td>
              <td class="sd-table-number" data-metric="cpu">{{ formatCores(pod.cpuCores) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </SdPanel>
  </div>
</template>
