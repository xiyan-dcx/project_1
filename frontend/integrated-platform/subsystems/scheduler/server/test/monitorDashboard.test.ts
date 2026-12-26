import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  createDashboardLoader,
  MonitorDashboardService,
  parseMonitorQuery,
  type MonitorDashboardPayload,
} from '../src/monitorDashboard.js';
import {
  numericValue,
  parsePrometheusMatrix,
  parsePrometheusVector,
} from '../src/prometheus.js';
import type { MonitorQueryClient } from '../src/prometheus.js';

function payload(name: string): MonitorDashboardPayload {
  return {
    summary: {
      totalNodes: 1,
      readyNodes: 1,
      runningPods: 1,
      pendingPods: 0,
      failedPods: 0,
      pressureNodes: 0,
      missingCollectors: 0,
      cpuRequestPercent: 10,
      memoryRequestPercent: 20,
    },
    nodes: [{
      name,
      ready: true,
      pressureConditions: [],
      cpuUsagePercent: 1,
      memoryUsagePercent: 2,
      rootDiskUsedPercent: 3,
      rootDiskAvailableBytes: 4,
      runningPods: 1,
      cpuUsageCores: 0.1,
      cpuRequestsCores: 0.1,
      cpuLimitsCores: 0.2,
      memoryUsageBytes: 100,
      memoryRequestsBytes: 100,
      memoryLimitsBytes: 200,
      collectorUp: true,
    }],
    trends: {
      nodeCpu: [],
      nodeMemory: [],
      rootDiskAvailable: [],
      podNetwork: [],
      namespaceCpu: [],
      namespaceMemory: [],
      podPhases: [],
    },
    namespaces: [],
    topPods: [],
    detail: null,
    warnings: [],
  };
}

test('parseMonitorQuery applies defaults and derives namespace from pod', () => {
  const parsed = parseMonitorQuery({
    range: '15m',
    pod: 'default/api-1',
    end: '1000',
  }, 12_345);

  assert.equal(parsed.range, '15m');
  assert.equal(parsed.namespace, 'default');
  assert.equal(parsed.pod, 'default/api-1');
  assert.equal(parsed.end, 1000);
  assert.equal(parseMonitorQuery({}, 12_345).range, '1h');
});

test('parseMonitorQuery rejects mismatched or malformed selectors', () => {
  assert.throws(() => parseMonitorQuery({
    namespace: 'other',
    pod: 'default/api-1',
  }), /pod must belong/);
  assert.throws(() => parseMonitorQuery({ node: 'node;bad' }));
  assert.throws(() => parseMonitorQuery({ range: '30d' }));
});

test('Prometheus parsers preserve null values and matrix timestamps', () => {
  const vector = parsePrometheusVector(JSON.stringify({
    status: 'success',
    data: {
      resultType: 'vector',
      result: [
        { metric: { node: 'a' }, value: [100, '1.5'] },
        { metric: { node: 'b' }, value: [100, 'NaN'] },
      ],
    },
  }));
  assert.equal(numericValue(vector[0].value[1]), 1.5);
  assert.equal(numericValue(vector[1].value[1]), null);

  const matrix = parsePrometheusMatrix(JSON.stringify({
    status: 'success',
    data: {
      resultType: 'matrix',
      result: [{ metric: { node: 'a' }, values: [[100, '1'], [130, '2']] }],
    },
  }));
  assert.deepEqual(matrix[0].values, [[100, '1'], [130, '2']]);
});

test('Prometheus parsers reject unsuccessful upstream responses', () => {
  assert.throws(
    () => parsePrometheusVector(JSON.stringify({ status: 'error', error: 'bad_data' })),
    /bad_data/,
  );
});

test('dashboard loader merges node status and keeps missing collectors as null', async () => {
  const client: MonitorQueryClient = {
    query: async (expression) => {
      if (expression.startsWith('max by(node)(kube_node_info')) {
        return [{ metric: { node: 'node-a' }, value: [100, '1'] }];
      }
      if (expression.includes('kube_node_status_condition')) {
        return [{
          metric: { node: 'node-a', condition: 'Ready', status: 'true' },
          value: [100, '1'],
        }];
      }
      if (expression.includes('kube_pod_status_phase{phase="Running"}') && expression.startsWith('count(')) {
        return [{ metric: {}, value: [100, '3'] }];
      }
      if (expression === 'kube_namespace_created') {
        return [{ metric: { namespace: 'empty-ns' }, value: [100, '1'] }];
      }
      return [];
    },
    queryRange: async () => [],
  };

  const result = await createDashboardLoader(client)(parseMonitorQuery({}, 100_000));

  assert.equal(result.nodes.length, 1);
  assert.equal(result.nodes[0].ready, true);
  assert.equal(result.nodes[0].collectorUp, null);
  assert.equal(result.summary.missingCollectors, 1);
  assert.equal(result.summary.runningPods, 3);
  assert.deepEqual(result.namespaces, [{
    namespace: 'empty-ns',
    pods: 0,
    services: 0,
    workloads: 0,
    configMaps: 0,
    secrets: 0,
  }]);
});

test('MonitorDashboardService caches fresh results and merges concurrent calls', async () => {
  let resolveLoad!: (value: MonitorDashboardPayload) => void;
  let calls = 0;
  let now = 1000;
  const service = new MonitorDashboardService(() => {
    calls += 1;
    return new Promise((resolve) => {
      resolveLoad = resolve;
    });
  }, { cacheTtlMs: 3000, clock: () => now });
  const query = parseMonitorQuery({ range: '1h' }, now);

  const first = service.get(query);
  const second = service.get(query);
  assert.equal(calls, 1);

  resolveLoad(payload('cached'));
  const [left, right] = await Promise.all([first, second]);
  assert.equal(left.nodes[0].name, 'cached');
  assert.equal(right.nodes[0].name, 'cached');

  const cached = await service.get(query);
  assert.equal(cached.meta.stale, false);
  assert.equal(calls, 1);

  now += 4000;
  const next = service.get(query);
  resolveLoad(payload('fresh'));
  assert.equal((await next).nodes[0].name, 'fresh');
  assert.equal(calls, 2);
});

test('MonitorDashboardService serves stale cache when the upstream fails', async () => {
  let now = 1000;
  let shouldFail = false;
  const service = new MonitorDashboardService(async () => {
    if (shouldFail) throw new Error('upstream unavailable');
    return payload('cached');
  }, { cacheTtlMs: 1000, clock: () => now });
  const query = parseMonitorQuery({ range: '6h' }, now);

  await service.get(query);
  now += 2000;
  shouldFail = true;
  const stale = await service.get(parseMonitorQuery({ range: '6h' }, now + 10_000));

  assert.equal(stale.meta.stale, true);
  assert.equal(stale.nodes[0].name, 'cached');
  assert.match(stale.meta.warnings[0], /Prometheus 暂时不可用/);
});

test('MonitorDashboardService surfaces an error when no cache exists', async () => {
  const service = new MonitorDashboardService(async () => {
    throw new Error('unavailable');
  });

  await assert.rejects(service.get(parseMonitorQuery({})), /unavailable/);
});
