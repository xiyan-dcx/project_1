<script setup lang="ts">
import { defineAsyncComponent } from 'vue'
import { AlertCircle, RefreshCw } from 'lucide-vue-next'
import { SdButton } from '@research/ui'
import DetailDrawer from '@/components/DetailDrawer.vue'
import MonitorHeader from '@/components/MonitorHeader.vue'
import NodeHealthTable from '@/components/NodeHealthTable.vue'
import ResourceTables from '@/components/ResourceTables.vue'
import SummaryGrid from '@/components/SummaryGrid.vue'
import { useMonitorDashboard } from '@/composables/useMonitorDashboard'

const MonitorChart = defineAsyncComponent(() => import('@/components/MonitorChart.vue'))
const monitor = useMonitorDashboard()
</script>

<template>
  <main class="sd-root sd-monitor-root">
    <MonitorHeader
      :filters="monitor.filters"
      :known-nodes="monitor.knownNodes.value"
      :known-namespaces="monitor.knownNamespaces.value"
      :connected="monitor.connected.value"
      :stale="monitor.stale.value"
      :loading="monitor.loading.value || monitor.refreshing.value"
      :has-filters="monitor.hasFilters.value"
      :meta="monitor.dashboard.value?.meta ?? null"
      :last-updated="monitor.lastUpdated.value"
      @refresh="monitor.refresh"
      @range="monitor.selectRange"
      @refresh-interval="monitor.setRefresh"
      @node="monitor.setNode"
      @namespace="monitor.setNamespace"
      @reset="monitor.resetFilters"
    />

    <div
      v-if="monitor.warnings.value.length"
      class="sd-notice"
      :data-tone="monitor.stale.value ? 'warning' : 'info'"
      role="status"
    >
      <AlertCircle :size="16" aria-hidden="true" />
      <span>{{ monitor.warnings.value.join(' ') }}</span>
    </div>

    <div v-if="monitor.error.value && monitor.dashboard.value" class="sd-notice" data-tone="warning" role="alert">
      <AlertCircle :size="16" aria-hidden="true" />
      <span>本次刷新失败，页面保留上次成功数据：{{ monitor.error.value }}</span>
      <SdButton variant="secondary" size="sm" @click="monitor.refresh">
        <RefreshCw :size="14" aria-hidden="true" />
        重试
      </SdButton>
    </div>

    <section v-if="monitor.loading.value && !monitor.dashboard.value" class="sd-monitor-loading" aria-live="polite">
      <div class="sd-loading-heading">
        <RefreshCw :size="18" class="sd-spin" aria-hidden="true" />
        <span>正在从 Prometheus 读取集群数据</span>
      </div>
      <div class="sd-summary-grid">
        <div v-for="index in 8" :key="index" class="sd-skeleton-card" />
      </div>
      <div class="sd-skeleton-panel" />
    </section>

    <section v-else-if="monitor.error.value && !monitor.dashboard.value" class="sd-monitor-error" role="alert">
      <AlertCircle :size="28" aria-hidden="true" />
      <h2>监控数据加载失败</h2>
      <p>{{ monitor.error.value }}</p>
      <p class="sd-caption">Prometheus 保持 ClusterIP，请检查后端服务代理权限和监控工作负载。</p>
      <SdButton @click="monitor.refresh">
        <RefreshCw :size="14" aria-hidden="true" />
        重新连接
      </SdButton>
    </section>

    <template v-else-if="monitor.dashboard.value">
      <SummaryGrid :summary="monitor.dashboard.value.summary" />

      <NodeHealthTable
        :nodes="monitor.dashboard.value.nodes"
        :selected-node="monitor.filters.node"
        @select="monitor.setNode"
      />

      <section class="sd-chart-grid" aria-label="集群趋势">
        <MonitorChart
          title="各节点 CPU 实际使用率"
          description="node-exporter 整机口径，两分钟速率"
          :series="monitor.dashboard.value.trends.nodeCpu"
          value-kind="percent"
        />
        <MonitorChart
          title="各节点内存实际使用率"
          description="含系统进程；不与容器申请量混用"
          :series="monitor.dashboard.value.trends.nodeMemory"
          value-kind="percent"
        />
        <MonitorChart
          title="各节点硬盘可用空间"
          description="节点根文件系统所在硬盘的剩余容量"
          :series="monitor.dashboard.value.trends.rootDiskAvailable"
          value-kind="bytes"
        />
        <MonitorChart
          title="Pod 网络吞吐"
          description="按节点汇总的容器网络流入与流出"
          :series="monitor.dashboard.value.trends.podNetwork"
          value-kind="bits"
        />
        <MonitorChart
          title="命名空间 CPU 实际用量"
          description="近两分钟容器 CPU 速率"
          :series="monitor.dashboard.value.trends.namespaceCpu"
          value-kind="cores"
        />
        <MonitorChart
          title="命名空间内存实际用量"
          description="容器 working set 汇总"
          :series="monitor.dashboard.value.trends.namespaceMemory"
          value-kind="bytes"
        />
        <MonitorChart
          title="运行 / 等待 Pod 趋势"
          description="当前筛选范围内的 Pod 阶段变化"
          :series="monitor.dashboard.value.trends.podPhases"
          value-kind="count"
          :height="210"
          class="sd-chart-wide"
        />
      </section>

      <ResourceTables
        :namespaces="monitor.dashboard.value.namespaces"
        :top-pods="monitor.dashboard.value.topPods"
        :selected-namespace="monitor.filters.namespace"
        @namespace="monitor.setNamespace"
        @pod="monitor.openPod"
      />
    </template>

    <DetailDrawer :detail="monitor.dashboard.value?.detail ?? null" @close="monitor.closePod" />
  </main>
</template>
