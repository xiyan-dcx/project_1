<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { LineChart } from 'echarts/charts'
import {
  AriaComponent,
  GridComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsOption, SeriesOption } from 'echarts'
import { SdBadge, SdEmptyState, SdPanel } from '@research/ui'
import type { MonitorSeries } from '@/types/monitor'
import { formatBits, formatBytes, formatCores, formatNumber, formatPercent } from '@/utils/format'

echarts.use([
  LineChart,
  AriaComponent,
  GridComponent,
  CanvasRenderer,
])

const props = withDefaults(defineProps<{
  title: string
  description?: string
  series: MonitorSeries[]
  valueKind: 'percent' | 'bytes' | 'bits' | 'cores' | 'count'
  height?: number
}>(), {
  description: '',
  height: 250,
})

const chartElement = ref<HTMLDivElement | null>(null)
let chart: ReturnType<typeof echarts.init> | null = null
let observer: ResizeObserver | null = null
let hoverFrame = 0
const chartColorTokens = ['--sd-cpu', '--sd-memory', '--sd-warning', '--sd-success', '--sd-info', '--sd-danger']
interface HoverRow {
  name: string
  value: string
  color: string
}
interface ChartHover {
  x: number
  left: number
  label: string
  rows: HoverRow[]
}
const hover = ref<ChartHover | null>(null)

const hasData = computed(() => props.series.some((series) =>
  series.points.some((point) => point.value !== null),
))

function cssColor(name: string, fallback: string) {
  if (!chartElement.value) return fallback
  return getComputedStyle(chartElement.value).getPropertyValue(name).trim() || fallback
}

function formatValue(value: unknown) {
  const numeric = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(numeric)) return '未采集'
  if (props.valueKind === 'percent') return formatPercent(numeric)
  if (props.valueKind === 'bytes') return formatBytes(numeric)
  if (props.valueKind === 'bits') return formatBits(numeric)
  if (props.valueKind === 'cores') return formatCores(numeric)
  return formatNumber(numeric)
}

function option(): EChartsOption {
  const fallbacks = ['#3569b5', '#277f92', '#8b650e', '#23775a', '#3264b8', '#a13a37']
  const colors = chartColorTokens.map((token, index) => cssColor(token, fallbacks[index]))
  const secondary = cssColor('--sd-secondary', '#666')
  const border = cssColor('--sd-border', '#ddd')
  const series: SeriesOption[] = props.series.map((item, index) => ({
    type: 'line',
    name: item.name,
    data: item.points.map((point) => [point.timestamp, point.value]),
    showSymbol: false,
    connectNulls: false,
    smooth: false,
    silent: true,
    animation: false,
    lineStyle: {
      width: props.series.length === 1 ? 2 : 1.5,
      color: colors[index % colors.length],
    },
    itemStyle: { color: colors[index % colors.length] },
  }))

  return {
    animation: false,
    color: colors,
    aria: {
      enabled: true,
      decal: { show: false },
      description: `${props.title}时间趋势图，${props.series.length} 个数据序列`,
    },
    grid: { left: 50, right: 16, top: 14, bottom: 46, containLabel: false },
    xAxis: {
      type: 'time',
      axisLine: { lineStyle: { color: border } },
      axisTick: { show: false },
      axisLabel: {
        color: secondary,
        fontSize: 11,
        hideOverlap: true,
      },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      min: props.valueKind === 'percent' ? 0 : undefined,
      max: props.valueKind === 'percent' ? 100 : undefined,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: secondary,
        fontSize: 11,
        formatter: (value: number) => formatValue(value),
      },
      splitLine: { lineStyle: { color: border, type: 'dashed' } },
    },
    series,
  }
}

function nearestPoint(points: MonitorSeries['points'], timestamp: number) {
  let low = 0
  let high = points.length - 1
  while (low < high) {
    const middle = Math.floor((low + high) / 2)
    if (points[middle].timestamp < timestamp) low = middle + 1
    else high = middle
  }

  const current = points[low]
  const previous = low > 0 ? points[low - 1] : null
  if (!previous) return current
  return Math.abs(previous.timestamp - timestamp) <= Math.abs(current.timestamp - timestamp)
    ? previous
    : current
}

function handlePointer(event: MouseEvent) {
  if (!chartElement.value) return
  if (hoverFrame) cancelAnimationFrame(hoverFrame)
  const clientX = event.clientX

  hoverFrame = requestAnimationFrame(() => {
    const element = chartElement.value
    if (!element) return
    const rect = element.getBoundingClientRect()
    const gridLeft = 50
    const gridRight = rect.width - 16
    const x = Math.min(gridRight, Math.max(gridLeft, clientX - rect.left))
    const reference = props.series.find((item) => item.points.length > 0)

    if (!reference) {
      hover.value = null
      return
    }

    const timestamps = reference.points
    const start = timestamps[0].timestamp
    const end = timestamps[timestamps.length - 1].timestamp
    if (end <= start) {
      hover.value = null
      return
    }

    const target = start + ((x - gridLeft) / (gridRight - gridLeft)) * (end - start)
    const timestamp = nearestPoint(timestamps, target).timestamp
    const rows = props.series.flatMap((item, index) => {
      if (item.points.length === 0) return []
      const point = nearestPoint(item.points, timestamp)
      return [{
        name: item.name,
        value: formatValue(point.value),
        color: `var(${chartColorTokens[index % chartColorTokens.length]})`,
      }]
    })

    hover.value = {
      x,
      left: Math.max(8, Math.min(rect.width - 268, x + 12)),
      label: new Intl.DateTimeFormat('zh-CN', {
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
      }).format(new Date(timestamp)),
      rows,
    }
  })
}

function clearPointer() {
  if (hoverFrame) cancelAnimationFrame(hoverFrame)
  hoverFrame = 0
  hover.value = null
}

function render() {
  if (!chartElement.value) return
  const instance = chart ?? echarts.init(chartElement.value, undefined, { renderer: 'canvas' })
  chart = instance
  instance.setOption(option(), true)
  if (!hasData.value) instance.clear()
}

onMounted(async () => {
  await nextTick()
  render()
  if (chartElement.value) {
    observer = new ResizeObserver(() => chart?.resize())
    observer.observe(chartElement.value)
  }
})

watch(() => [props.series, props.valueKind], render, { deep: true })

onBeforeUnmount(() => {
  clearPointer()
  observer?.disconnect()
  observer = null
  chart?.dispose()
  chart = null
})
</script>

<template>
  <SdPanel class="sd-chart-panel" body-class="sd-chart-body">
    <template #title>{{ title }}</template>
    <template v-if="description" #description>{{ description }}</template>
    <template #actions><SdBadge>{{ series.length }} 序列</SdBadge></template>
    <SdEmptyState
      v-if="!hasData"
      title="暂无采集数据"
      description="当前筛选范围没有可展示的样本，不代表指标为零"
    />
    <template v-else>
      <div class="sd-chart-legend" aria-label="数据序列图例">
        <span v-for="(item, index) in series" :key="item.name" class="sd-chart-legend-item">
          <span
            class="sd-chart-legend-swatch"
            :style="{ backgroundColor: `var(${chartColorTokens[index % chartColorTokens.length]})` }"
            aria-hidden="true"
          />
          <span>{{ item.name }}</span>
        </span>
      </div>
      <div class="sd-chart-frame" :style="{ height: `${height}px` }">
        <div
          ref="chartElement"
          class="sd-chart-canvas"
          role="img"
          :aria-label="`${title}，共 ${series.length} 个序列`"
          @mousemove="handlePointer"
          @mouseleave="clearPointer"
        />
        <span
          v-if="hover"
          class="sd-chart-cursor"
          :style="{ left: `${hover.x}px` }"
          aria-hidden="true"
        />
        <div
          v-if="hover"
          class="sd-chart-tooltip"
          :style="{ left: `${hover.left}px` }"
          role="status"
        >
          <strong>{{ hover.label }}</strong>
          <div class="sd-chart-tooltip-rows">
            <div v-for="row in hover.rows" :key="row.name" class="sd-chart-tooltip-row">
              <span class="sd-chart-tooltip-name">
                <span class="sd-chart-tooltip-dot" :style="{ backgroundColor: row.color }" aria-hidden="true" />
                {{ row.name }}
              </span>
              <span>{{ row.value }}</span>
            </div>
          </div>
        </div>
      </div>
    </template>
  </SdPanel>
</template>
