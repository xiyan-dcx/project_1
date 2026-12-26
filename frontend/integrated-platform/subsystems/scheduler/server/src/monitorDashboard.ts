import { z } from 'zod';
import type {
  MonitorDashboard,
  MonitorDetail,
  MonitorNode,
  MonitorQuery,
  MonitorRange,
  MonitorSeries,
  NamespaceResourceRow,
  PodDetail,
  TopPodRow,
} from './monitorTypes.js';
import {
  MONITOR_RANGES,
} from './monitorTypes.js';
import type { MonitorQueryClient, PrometheusMatrix, PrometheusVector } from './prometheus.js';
import { numericValue } from './prometheus.js';

const RANGE_SECONDS: Record<MonitorRange, number> = {
  '15m': 15 * 60,
  '1h': 60 * 60,
  '6h': 6 * 60 * 60,
  '24h': 24 * 60 * 60,
  '7d': 7 * 24 * 60 * 60,
};

export const RANGE_STEPS: Record<MonitorRange, number> = {
  '15m': 15,
  '1h': 30,
  '6h': 60,
  '24h': 5 * 60,
  '7d': 20 * 60,
};

const kubeName = /^[a-z0-9](?:[-a-z0-9.]*[a-z0-9])?$/;
export const monitorQuerySchema = z.object({
  range: z.enum(MONITOR_RANGES).default('1h'),
  node: z.string().regex(kubeName).optional(),
  namespace: z.string().regex(kubeName).optional(),
  pod: z.string()
    .regex(/^[a-z0-9](?:[-a-z0-9.]*[a-z0-9])?\/[a-z0-9](?:[-a-z0-9.]*[a-z0-9])?$/)
    .optional(),
  end: z.coerce.number().finite().positive().optional(),
});

export function parseMonitorQuery(input: unknown, now = Date.now()): MonitorQuery {
  const parsed = monitorQuerySchema.parse(input);
  const podParts = parsed.pod?.split('/');
  const podNamespace = podParts?.[0];

  if (parsed.namespace && podNamespace && parsed.namespace !== podNamespace) {
    throw new z.ZodError([{
      code: z.ZodIssueCode.custom,
      path: ['pod'],
      message: 'pod must belong to the selected namespace',
    }]);
  }

  return {
    range: parsed.range,
    node: parsed.node,
    namespace: parsed.namespace ?? podNamespace,
    pod: parsed.pod,
    end: Math.floor(parsed.end ?? now / 1000),
  };
}

function labelMatcher(key: string, value?: string): string {
  if (!value) return '';
  return `${key}="${value.replaceAll('\\', '\\\\').replaceAll('"', '\\"')}"`;
}

function mergeMatchers(...matchers: string[]): string {
  return matchers.filter(Boolean).join(',');
}

function vectorMap(rows: PrometheusVector[], label = 'node'): Map<string, number | null> {
  return new Map(rows.map((row) => [row.metric[label] ?? '', numericValue(row.value[1])]));
}

function sumNullable(values: Iterable<number | null>): number | null {
  let found = false;
  let total = 0;
  for (const value of values) {
    if (value === null) continue;
    found = true;
    total += value;
  }
  return found ? total : null;
}

function ratio(numerator: number | null, denominator: number | null): number | null {
  if (numerator === null || denominator === null || denominator === 0) return null;
  return (numerator / denominator) * 100;
}

function matrixSeries(
  rows: PrometheusMatrix[],
  nameLabel: string,
  prefix = '',
): MonitorSeries[] {
  return rows.map((row) => ({
    name: `${prefix}${row.metric[nameLabel] ?? 'unknown'}`,
    labels: row.metric,
    points: row.values.map(([timestamp, value]) => ({
      timestamp: Math.round(timestamp * 1000),
      value: numericValue(value),
    })),
  }));
}

function podFilters(query: MonitorQuery): string {
  const parts = [
    labelMatcher('node', query.node),
    labelMatcher('namespace', query.namespace),
  ];

  if (query.pod) {
    parts.push(labelMatcher('pod', query.pod.split('/')[1]));
  }

  return mergeMatchers(...parts);
}

function nodeFilter(query: MonitorQuery): string {
  return labelMatcher('node', query.node);
}

function exporterFilter(query: MonitorQuery): string {
  return labelMatcher('instance', query.node);
}

function selector(metric: string, matchers: string): string {
  return matchers ? `${metric}{${matchers}}` : metric;
}

function rangeExpression(expression: string, query: MonitorQuery): string {
  return expression
    .replaceAll('__NODE_FILTER__', exporterFilter(query))
    .replaceAll('__KUBE_NODE_FILTER__', nodeFilter(query))
    .replaceAll('__POD_FILTER__', podFilters(query));
}

function seriesParams(query: MonitorQuery) {
  const start = query.end - RANGE_SECONDS[query.range];
  return { start, end: query.end, step: RANGE_STEPS[query.range] };
}

async function loadPodDetail(
  client: MonitorQueryClient,
  query: MonitorQuery,
  namespace: string,
  pod: string,
): Promise<PodDetail> {
  const podQuery: MonitorQuery = { ...query, namespace, pod: `${namespace}/${pod}` };
  const range = seriesParams(query);
  const base = `container!="",container!="POD",namespace="${namespace}",pod="${pod}"`;

  const [
    cpu,
    memoryWorkingSet,
    memoryRss,
    cpuRequest,
    cpuLimit,
    memoryRequest,
    memoryLimit,
    restarts,
    created,
    networkReceive,
    networkTransmit,
  ] = await Promise.all([
    client.query(`sum(rate(container_cpu_usage_seconds_total{${base}}[2m]))`, query.end),
    client.query(`sum(container_memory_working_set_bytes{${base}})`, query.end),
    client.query(`sum(container_memory_rss{${base}})`, query.end),
    client.query(`sum(kube_pod_container_resource_requests{${base},resource="cpu"})`, query.end),
    client.query(`sum(kube_pod_container_resource_limits{${base},resource="cpu"})`, query.end),
    client.query(`sum(kube_pod_container_resource_requests{${base},resource="memory"})`, query.end),
    client.query(`sum(kube_pod_container_resource_limits{${base},resource="memory"})`, query.end),
    client.query(`sum(kube_pod_container_status_restarts_total{namespace="${namespace}",pod="${pod}"})`, query.end),
    client.query(`time() - max(kube_pod_created{namespace="${namespace}",pod="${pod}"})`, query.end),
    client.queryRange(
      rangeExpression(
        `sum(rate(container_network_receive_bytes_total{__POD_FILTER__}[2m]) * 8)`,
        podQuery,
      ),
      range.start,
      range.end,
      range.step,
    ),
    client.queryRange(
      rangeExpression(
        `sum(rate(container_network_transmit_bytes_total{__POD_FILTER__}[2m]) * 8)`,
        podQuery,
      ),
      range.start,
      range.end,
      range.step,
    ),
  ]);

  const scalar = (rows: PrometheusVector[]) => (rows[0] ? numericValue(rows[0].value[1]) : null);
  const node = (await client.query(`max by(node)(kube_pod_info{namespace="${namespace}",pod="${pod}"})`, query.end))[0]
    ?.metric.node ?? '';
  const cpuSeries = await client.queryRange(
    `sum(rate(container_cpu_usage_seconds_total{${base}}[2m]))`,
    range.start,
    range.end,
    range.step,
  );
  const workingSetSeries = await client.queryRange(
    `sum(container_memory_working_set_bytes{${base}})`,
    range.start,
    range.end,
    range.step,
  );
  const rssSeries = await client.queryRange(
    `sum(container_memory_rss{${base}})`,
    range.start,
    range.end,
    range.step,
  );

  return {
    kind: 'pod',
    namespace,
    pod,
    node,
    cpuCores: scalar(cpu),
    memoryWorkingSetBytes: scalar(memoryWorkingSet),
    memoryRssBytes: scalar(memoryRss),
    cpuRequestCores: scalar(cpuRequest),
    cpuLimitCores: scalar(cpuLimit),
    memoryRequestBytes: scalar(memoryRequest),
    memoryLimitBytes: scalar(memoryLimit),
    restarts: scalar(restarts),
    ageSeconds: scalar(created),
    series: {
      cpu: matrixSeries(cpuSeries, 'pod', 'CPU ').map((item) => ({ ...item, name: 'CPU 使用' })),
      memory: [
        ...matrixSeries(workingSetSeries, 'pod', 'WSS ').map((item) => ({ ...item, name: 'WSS' })),
        ...matrixSeries(rssSeries, 'pod', 'RSS ').map((item) => ({ ...item, name: 'RSS' })),
      ],
      network: [
        ...matrixSeries(networkReceive, 'pod', '流入 ').map((item) => ({ ...item, name: '流入' })),
        ...matrixSeries(networkTransmit, 'pod', '流出 ').map((item) => ({ ...item, name: '流出' })),
      ],
    },
  };
}

export type MonitorDashboardPayload = Omit<MonitorDashboard, 'meta'> & { warnings?: string[] };

export function createDashboardLoader(client: MonitorQueryClient) {
  return async (query: MonitorQuery): Promise<MonitorDashboardPayload> => {
    const range = seriesParams(query);
    const kubeNode = nodeFilter(query);
    const exporter = exporterFilter(query);
    const pods = podFilters(query);
    const namespaceFilter = labelMatcher('namespace', query.namespace);
    const namespaceAllFilter = namespaceFilter ? `${namespaceFilter},` : '';

    const [
      nodeInfo,
      nodeConditions,
      cpuUsagePercent,
      memoryUsagePercent,
      rootDiskUsedPercent,
      rootDiskAvailable,
      runningPodsByNode,
      collectorUp,
      cpuAllocatable,
      memoryAllocatable,
      cpuRequests,
      cpuLimits,
      memoryRequests,
      memoryLimits,
      runningPodsTotal,
      pendingPodsTotal,
      failedPodsTotal,
      cpuRequestsTotal,
      cpuAllocatableTotal,
      memoryRequestsTotal,
      memoryAllocatableTotal,
      namespacePods,
      namespaceServices,
      namespaceWorkloads,
      namespaceConfigMaps,
      namespaceSecrets,
      namespaceCreated,
      topPods,
      cpuTrend,
      memoryTrend,
      diskTrend,
      networkReceiveTrend,
      networkTransmitTrend,
      namespaceCpuTrend,
      namespaceMemoryTrend,
      runningPodsTrend,
      pendingPodsTrend,
    ] = await Promise.all([
      client.query(`max by(node)(kube_node_info{${kubeNode}})`, query.end),
      client.query(
        `max by(node,condition,status)(kube_node_status_condition{${kubeNode}${kubeNode ? ',' : ''}condition=~"Ready|DiskPressure|MemoryPressure|PIDPressure|NetworkUnavailable",status=~"true|unknown"} == 1)`,
        query.end,
      ),
      client.query(
        `label_replace(100 * (1 - avg by(instance)(rate(node_cpu_seconds_total{job="node-exporter",mode="idle"${exporter ? `,${exporter}` : ''}}[2m]))), "node", "$1", "instance", "(.*)")`,
        query.end,
      ),
      client.query(
        `label_replace(100 * (1 - node_memory_MemAvailable_bytes{job="node-exporter"${exporter ? `,${exporter}` : ''}} / node_memory_MemTotal_bytes{job="node-exporter"${exporter ? `,${exporter}` : ''}}), "node", "$1", "instance", "(.*)")`,
        query.end,
      ),
      client.query(
        `label_replace(100 * (1 - node_filesystem_avail_bytes{job="node-exporter",mountpoint="/",fstype!~"tmpfs|overlay|squashfs"${exporter ? `,${exporter}` : ''}} / node_filesystem_size_bytes{job="node-exporter",mountpoint="/",fstype!~"tmpfs|overlay|squashfs"${exporter ? `,${exporter}` : ''}}), "node", "$1", "instance", "(.*)")`,
        query.end,
      ),
      client.query(
        `label_replace(node_filesystem_avail_bytes{job="node-exporter",mountpoint="/",fstype!~"tmpfs|overlay|squashfs"${exporter ? `,${exporter}` : ''}}, "node", "$1", "instance", "(.*)")`,
        query.end,
      ),
      client.query(
        `sum by(node)(kube_pod_info{${pods}} and on(namespace,pod)(kube_pod_status_phase{phase="Running"} == 1))`,
        query.end,
      ),
      client.query(
        `label_replace(up{job="node-exporter"${exporter ? `,${exporter}` : ''}}, "node", "$1", "instance", "(.*)")`,
        query.end,
      ),
      client.query(
        `sum by(node)(kube_node_status_allocatable{${kubeNode}${kubeNode ? ',' : ''}resource="cpu",unit="core"})`,
        query.end,
      ),
      client.query(
        `sum by(node)(kube_node_status_allocatable{${kubeNode}${kubeNode ? ',' : ''}resource="memory",unit="byte"})`,
        query.end,
      ),
      client.query(
        `sum by(node)(kube_pod_container_resource_requests{${pods}${pods ? ',' : ''}resource="cpu",unit="core"})`,
        query.end,
      ),
      client.query(
        `sum by(node)(kube_pod_container_resource_limits{${pods}${pods ? ',' : ''}resource="cpu",unit="core"})`,
        query.end,
      ),
      client.query(
        `sum by(node)(kube_pod_container_resource_requests{${pods}${pods ? ',' : ''}resource="memory",unit="byte"})`,
        query.end,
      ),
      client.query(
        `sum by(node)(kube_pod_container_resource_limits{${pods}${pods ? ',' : ''}resource="memory",unit="byte"})`,
        query.end,
      ),
      client.query(
        `count(kube_pod_info{${pods}} and on(namespace,pod)(kube_pod_status_phase{phase="Running"} == 1)) or vector(0)`,
        query.end,
      ),
      client.query(
        `count(kube_pod_info{${pods}} and on(namespace,pod)(kube_pod_status_phase{phase="Pending"} == 1)) or vector(0)`,
        query.end,
      ),
      client.query(
        `count(kube_pod_info{${pods}} and on(namespace,pod)(kube_pod_status_phase{phase="Failed"} == 1)) or vector(0)`,
        query.end,
      ),
      client.query(
        `sum(kube_pod_container_resource_requests{${pods}${pods ? ',' : ''}resource="cpu",unit="core"})`,
        query.end,
      ),
      client.query(
        `sum(kube_node_status_allocatable{${kubeNode}${kubeNode ? ',' : ''}resource="cpu",unit="core"})`,
        query.end,
      ),
      client.query(
        `sum(kube_pod_container_resource_requests{${pods}${pods ? ',' : ''}resource="memory",unit="byte"})`,
        query.end,
      ),
      client.query(
        `sum(kube_node_status_allocatable{${kubeNode}${kubeNode ? ',' : ''}resource="memory",unit="byte"})`,
        query.end,
      ),
      client.query(`count(kube_pod_info{${kubeNode}}) by(namespace)`, query.end),
      client.query('count(kube_service_info) by(namespace)', query.end),
      client.query(
        `count by(namespace)({__name__=~"kube_deployment_metadata_generation|kube_daemonset_metadata_generation|kube_statefulset_metadata_generation"})`,
        query.end,
      ),
      client.query('count(kube_configmap_info) by(namespace)', query.end),
      client.query('count(kube_secret_info) by(namespace)', query.end),
      client.query('kube_namespace_created', query.end),
      client.query(
        `topk(8, sum by(namespace,pod,node)(rate(container_cpu_usage_seconds_total{${pods}${pods ? ',' : ''}container!="",container!="POD"}[2m])))`,
        query.end,
      ),
      client.queryRange(
        `label_replace(100 * (1 - avg by(instance)(rate(node_cpu_seconds_total{job="node-exporter",mode="idle"${exporter ? `,${exporter}` : ''}}[2m]))), "node", "$1", "instance", "(.*)")`,
        range.start,
        range.end,
        range.step,
      ),
      client.queryRange(
        `label_replace(100 * (1 - node_memory_MemAvailable_bytes{job="node-exporter"${exporter ? `,${exporter}` : ''}} / node_memory_MemTotal_bytes{job="node-exporter"${exporter ? `,${exporter}` : ''}}), "node", "$1", "instance", "(.*)")`,
        range.start,
        range.end,
        range.step,
      ),
      client.queryRange(
        `label_replace(node_filesystem_avail_bytes{job="node-exporter",mountpoint="/",fstype!~"tmpfs|overlay|squashfs"${exporter ? `,${exporter}` : ''}}, "node", "$1", "instance", "(.*)")`,
        range.start,
        range.end,
        range.step,
      ),
      client.queryRange(
        `sum by(node)(rate(container_network_receive_bytes_total{${pods}}[2m]) * 8)`,
        range.start,
        range.end,
        range.step,
      ),
      client.queryRange(
        `sum by(node)(rate(container_network_transmit_bytes_total{${pods}}[2m]) * 8)`,
        range.start,
        range.end,
        range.step,
      ),
      client.queryRange(
        `sum by(namespace)(rate(container_cpu_usage_seconds_total{${namespaceAllFilter}container!="",container!="POD"}[2m]))`,
        range.start,
        range.end,
        range.step,
      ),
      client.queryRange(
        `sum by(namespace)(container_memory_working_set_bytes{${namespaceAllFilter}container!="",container!="POD"})`,
        range.start,
        range.end,
        range.step,
      ),
      client.queryRange(
        `count(kube_pod_info{${pods}} and on(namespace,pod)(kube_pod_status_phase{phase="Running"} == 1)) or vector(0)`,
        range.start,
        range.end,
        range.step,
      ),
      client.queryRange(
        `count(kube_pod_info{${pods}} and on(namespace,pod)(kube_pod_status_phase{phase="Pending"} == 1)) or vector(0)`,
        range.start,
        range.end,
        range.step,
      ),
    ]);

    const conditionRows = nodeConditions;
    const nodeNames = [...new Set(nodeInfo.map((row) => row.metric.node).filter(Boolean))].sort();
    const cpuUsage = vectorMap(cpuUsagePercent);
    const memoryUsage = vectorMap(memoryUsagePercent);
    const diskUsage = vectorMap(rootDiskUsedPercent);
    const diskAvailable = vectorMap(rootDiskAvailable);
    const runningByNode = vectorMap(runningPodsByNode);
    const collectors = vectorMap(collectorUp);
    const cpuAlloc = vectorMap(cpuAllocatable);
    const memoryAlloc = vectorMap(memoryAllocatable);
    const cpuReq = vectorMap(cpuRequests);
    const cpuLimit = vectorMap(cpuLimits);
    const memoryReq = vectorMap(memoryRequests);
    const memoryLimit = vectorMap(memoryLimits);

    const nodes: MonitorNode[] = nodeNames.map((name) => {
      const readyRows = conditionRows.filter((row) => row.metric.node === name && row.metric.condition === 'Ready');
      const ready = readyRows.length
        ? readyRows.some((row) => row.metric.status === 'true' && numericValue(row.value[1]) === 1)
        : null;
      const pressureConditions = conditionRows
        .filter((row) => row.metric.node === name
          && row.metric.condition !== 'Ready'
          && (row.metric.status === 'true' || row.metric.status === 'unknown')
          && numericValue(row.value[1]) === 1)
        .map((row) => row.metric.condition)
        .filter(Boolean);
      const allocCpu = cpuAlloc.get(name) ?? null;
      const allocMemory = memoryAlloc.get(name) ?? null;
      const usageCpuPercent = cpuUsage.get(name) ?? null;
      const usageMemoryPercent = memoryUsage.get(name) ?? null;
      const collector = collectors.get(name);

      return {
        name,
        ready,
        pressureConditions: [...new Set(pressureConditions)],
        cpuUsagePercent: usageCpuPercent,
        memoryUsagePercent: usageMemoryPercent,
        rootDiskUsedPercent: diskUsage.get(name) ?? null,
        rootDiskAvailableBytes: diskAvailable.get(name) ?? null,
        runningPods: runningByNode.get(name) ?? null,
        cpuUsageCores: usageCpuPercent === null || allocCpu === null ? null : usageCpuPercent * allocCpu / 100,
        cpuRequestsCores: cpuReq.get(name) ?? null,
        cpuLimitsCores: cpuLimit.get(name) ?? null,
        memoryUsageBytes: usageMemoryPercent === null || allocMemory === null
          ? null
          : usageMemoryPercent * allocMemory / 100,
        memoryRequestsBytes: memoryReq.get(name) ?? null,
        memoryLimitsBytes: memoryLimit.get(name) ?? null,
        collectorUp: collector === undefined || collector === null ? null : collector === 1,
      };
    });

    const scalar = (rows: PrometheusVector[]) => (rows[0] ? numericValue(rows[0].value[1]) : null);
    const namespaceMaps = {
      pods: vectorMap(namespacePods, 'namespace'),
      services: vectorMap(namespaceServices, 'namespace'),
      workloads: vectorMap(namespaceWorkloads, 'namespace'),
      configMaps: vectorMap(namespaceConfigMaps, 'namespace'),
      secrets: vectorMap(namespaceSecrets, 'namespace'),
    };
    const namespaceNames = [...new Set(
      namespaceCreated
        .map((row) => row.metric.namespace)
        .filter(Boolean),
    )].sort();
    const namespaceMetricsAvailable = namespaceNames.length > 0;
    const namespaces: NamespaceResourceRow[] = namespaceNames.map((namespace) => ({
      namespace,
      pods: namespaceMetricsAvailable ? namespaceMaps.pods.get(namespace) ?? 0 : null,
      services: namespaceMetricsAvailable ? namespaceMaps.services.get(namespace) ?? 0 : null,
      workloads: namespaceMetricsAvailable ? namespaceMaps.workloads.get(namespace) ?? 0 : null,
      configMaps: namespaceMetricsAvailable ? namespaceMaps.configMaps.get(namespace) ?? 0 : null,
      secrets: namespaceMetricsAvailable ? namespaceMaps.secrets.get(namespace) ?? 0 : null,
    }));

    const topPodRows: TopPodRow[] = topPods.map((row) => ({
      namespace: row.metric.namespace ?? '',
      pod: row.metric.pod ?? '',
      node: row.metric.node ?? '',
      cpuCores: numericValue(row.value[1]),
    })).filter((row) => row.namespace && row.pod);

    const totalRequest =
      sumNullable(cpuReq.values()) ?? scalar(cpuRequestsTotal);
    const totalCpuAlloc =
      sumNullable(cpuAlloc.values()) ?? scalar(cpuAllocatableTotal);
    const totalMemoryRequest =
      sumNullable(memoryReq.values()) ?? scalar(memoryRequestsTotal);
    const totalMemoryAlloc =
      sumNullable(memoryAlloc.values()) ?? scalar(memoryAllocatableTotal);
    const missingCollectors = nodes.filter((node) => node.collectorUp !== true).length;
    const warnings = missingCollectors
      ? [`${missingCollectors} 个节点缺少 node-exporter 采集，相关指标显示为“未采集”。`]
      : [];

    const selectedPod = query.pod?.split('/');
    let detail: MonitorDetail | null = null;
    if (selectedPod && selectedPod.length === 2) {
      detail = await loadPodDetail(client, query, selectedPod[0], selectedPod[1]);
    } else if (query.node) {
      detail = {
        kind: 'node',
        node: query.node,
        metrics: nodes.find((node) => node.name === query.node) ?? null,
      };
    } else if (query.namespace) {
      detail = {
        kind: 'namespace',
        namespace: query.namespace,
        metrics: namespaces.find((row) => row.namespace === query.namespace) ?? null,
      };
    }

    return {
      summary: {
        totalNodes: nodes.length || null,
        readyNodes: nodes.length ? nodes.filter((node) => node.ready === true).length : null,
        runningPods: scalar(runningPodsTotal),
        pendingPods: scalar(pendingPodsTotal),
        failedPods: scalar(failedPodsTotal),
        pressureNodes: nodes.length
          ? nodes.filter((node) => node.pressureConditions.length > 0).length
          : null,
        missingCollectors: nodes.length ? missingCollectors : null,
        cpuRequestPercent: ratio(totalRequest, totalCpuAlloc),
        memoryRequestPercent: ratio(totalMemoryRequest, totalMemoryAlloc),
      },
      nodes,
      trends: {
        nodeCpu: matrixSeries(cpuTrend, 'node'),
        nodeMemory: matrixSeries(memoryTrend, 'node'),
        rootDiskAvailable: matrixSeries(diskTrend, 'node'),
        podNetwork: [
          ...matrixSeries(networkReceiveTrend, 'node', '流入 '),
          ...matrixSeries(networkTransmitTrend, 'node', '流出 '),
        ],
        namespaceCpu: matrixSeries(namespaceCpuTrend, 'namespace'),
        namespaceMemory: matrixSeries(namespaceMemoryTrend, 'namespace'),
        podPhases: [
          ...matrixSeries(runningPodsTrend, '__name__', '').map((item) => ({ ...item, name: '运行中' })),
          ...matrixSeries(pendingPodsTrend, '__name__', '').map((item) => ({ ...item, name: '等待中' })),
        ],
      },
      namespaces,
      topPods: topPodRows,
      detail,
      warnings,
    };
  };
}

interface CacheEntry {
  createdAt: number;
  value: MonitorDashboardPayload;
}

export class MonitorDashboardService {
  private readonly cache = new Map<string, CacheEntry>();
  private readonly inFlight = new Map<string, Promise<MonitorDashboard>>();

  constructor(
    private readonly loader: (query: MonitorQuery) => Promise<MonitorDashboardPayload>,
    private readonly options: { cacheTtlMs?: number; clock?: () => number } = {},
  ) {}

  async get(query: MonitorQuery): Promise<MonitorDashboard> {
    const key = JSON.stringify(query);
    const latestKey = JSON.stringify({ ...query, end: undefined });
    const latest = this.cache.get(latestKey);
    const now = this.options.clock?.() ?? Date.now();
    const cacheTtlMs = this.options.cacheTtlMs ?? 3000;
    const cached = this.cache.get(key);

    const fresh = cached && now - cached.createdAt < cacheTtlMs
      ? cached
      : latest && now - latest.createdAt < cacheTtlMs
        ? latest
        : null;

    if (fresh) {
      return {
        ...fresh.value,
        meta: {
          generatedAt: fresh.createdAt,
          range: query.range,
          stepSeconds: RANGE_STEPS[query.range],
          stale: false,
          warnings: fresh.value.warnings ?? [],
        },
      };
    }

    const running = this.inFlight.get(latestKey);
    if (running) return running;

    const request = this.loader(query)
      .then((value) => {
        const createdAt = this.options.clock?.() ?? Date.now();
        this.cache.set(key, { createdAt, value });
        this.cache.set(latestKey, { createdAt, value });
        this.inFlight.delete(latestKey);
        return {
          ...value,
          meta: {
            generatedAt: createdAt,
            range: query.range,
            stepSeconds: RANGE_STEPS[query.range],
            stale: false,
            warnings: value.warnings ?? [],
          },
        };
      })
      .catch((error: unknown) => {
        this.inFlight.delete(latestKey);
        if (latest) {
          return {
            ...latest.value,
            meta: {
              generatedAt: latest.createdAt,
              range: query.range,
              stepSeconds: RANGE_STEPS[query.range],
              stale: true,
              warnings: [
                ...(latest.value.warnings ?? []),
                `Prometheus 暂时不可用，正在显示 ${new Date(latest.createdAt).toLocaleString('zh-CN')} 的缓存。`,
              ],
            },
          };
        }
        throw error;
      });

    this.inFlight.set(latestKey, request);
    return request;
  }
}
