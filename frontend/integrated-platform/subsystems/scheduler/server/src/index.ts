import cors from 'cors';
import express from 'express';
import nodeFetch from 'node-fetch';
import type { V1Binding, V1ConfigMap, V1Container, V1Node, V1Pod, V1PodList } from '@kubernetes/client-node';
import { z } from 'zod';
import { config } from './config.js';
import { addEventClient, broadcast, eventClientCount, removeEventClient, sendComment, sendEvent } from './events.js';
import {
  buildMirrorNodes,
  canFit,
  IntentParseError,
  parseIntent,
  scoreCandidates,
  scoringInput,
  scorePodOnNode,
  type IntentDocument,
} from './hybridscore.js';
import { createK8sClients } from './k8sClient.js';
import { describeK8sError } from './k8sError.js';
import { mapNodeMetrics } from './metrics.js';
import {
  createDashboardLoader,
  MonitorDashboardService,
  parseMonitorQuery,
} from './monitorDashboard.js';
import { KubernetesPrometheusClient } from './prometheus.js';
import {
  buildSnapshot,
  isManagedPod,
  MANAGED_LABEL,
  MANAGED_LABEL_VALUE,
  mapPodToTask,
  nodeContentSignature,
  podId,
  terminalTimestamp,
} from './snapshot.js';
import { decideTargetNode } from './scheduler.js';
import { SchedulerLogWatcher } from './schedulerLog.js';
import type { FinalScoreDecision } from './schedulerLog.js';
import type { K8sSnapshot, SchedulerStrategy, Task } from './types.js';
import type { ScheduledPayload } from './types.js';

const app = express();
const clients = createK8sClients();
const prometheusClient = new KubernetesPrometheusClient(clients.kc, {
  namespace: config.prometheusNamespace,
  service: config.prometheusService,
  port: config.prometheusPort,
  timeoutMs: config.prometheusTimeoutMs,
});
const monitorDashboardService = new MonitorDashboardService(
  createDashboardLoader(prometheusClient),
  { cacheTtlMs: config.monitorCacheTtlMs },
);
let metricsAvailable = false;
let lastMetricsError: string | null = null;
let prometheusAvailable = false;
let lastPrometheusError: string | null = null;
let snapshotBroadcastTimer: ReturnType<typeof setTimeout> | null = null;
const defaultPodLimitPerNode = 200;
const maxPodLimitPerNode = 1000;
const snapshotCacheTtlMs = 3000;
let snapshotCache: { podLimitPerNode: number; snapshot: K8sSnapshot; createdAt: number } | null = null;
let snapshotInFlight: { podLimitPerNode: number; promise: Promise<K8sSnapshot> } | null = null;
let lastState: { nodes: V1Node[]; pods: V1Pod[]; loadedAt: number } | null = null;
let knownBoundPods: Set<string> | null = null;
let intentDoc: IntentDocument | null = null;
let intentError: string | null = null;
let intentLoadedAt = 0;
const intentPollIntervalMs = 30000;
const recentScheduled: ScheduledPayload[] = [];
const recentScheduledLimit = 60;
/** podKey -> node, so parsed scores can be labelled with the real binding. */
const recentBinds = new Map<string, string>();
/**
 * Offset between this process' clock and the cluster's, derived from the API
 * server Date header. Only applied when it is large enough to be a real skew
 * (a lab host can run seconds off), because the header only has second
 * precision and would otherwise add error on a correctly synced host.
 */
let clusterClockOffsetMs = 0;
const schedulerLogWatcher = new SchedulerLogWatcher(
  {
    findPod: async (signal) => {
      const pods = await callCore<{ items: V1Pod[] }>('listNamespacedPod', {
        namespace: 'kube-system',
        labelSelector: 'app=hybridscheduler',
      }, { promiseMiddleware: [{ pre: async (context: import('@kubernetes/client-node/dist/gen/http/http.js').RequestContext) => {
        if (signal) context.setSignal(signal);
        return context;
      } }] });
      const running = (pods.items ?? []).find(
        (pod) => pod.status?.phase === 'Running' && !pod.metadata?.deletionTimestamp,
      );

      return running?.metadata?.name ?? null;
    },
    readLog: async (podName, sinceTime, signal) => {
      const text = await callCore<string | { body: string }>('readNamespacedPodLog', {
        name: podName,
        namespace: 'kube-system',
        container: 'hybridscheduler',
        // This client exposes sinceSeconds, not sinceTime. A relative window
        // also tolerates different clocks on the API host and scheduler node.
        sinceSeconds: sinceTime ? Math.max(2, Math.ceil((Date.now() - Date.parse(sinceTime)) / 1000)) : undefined,
        tailLines: 20000,
      }, { promiseMiddleware: [{ pre: async (context: import('@kubernetes/client-node/dist/gen/http/http.js').RequestContext) => {
        if (signal) context.setSignal(signal);
        return context;
      } }] });

      return typeof text === 'string' ? text : text.body;
    },
  },
  (decision: FinalScoreDecision) => {
    // The scheduler's own numbers beat the mirror; publish them as they arrive.
    broadcast({
      type: 'finalScore',
      finalScore: { ...decision, chosenNode: recentBinds.get(decision.podKey) },
    });
  },
);

const clusterNow = () => Date.now() + clusterClockOffsetMs;

async function syncClusterClock() {
  try {
    const cluster = clients.kc.getCurrentCluster();
    if (!cluster) return;

    // applyToFetchOptions produces node-fetch options (agent, ca, client certs),
    // so the request must go through node-fetch rather than the global fetch.
    const init = await clients.kc.applyToFetchOptions({});
    let best = Number.NEGATIVE_INFINITY;

    // The Date header only has second precision, so every single sample
    // under-estimates the offset; the maximum over several samples approaches it.
    for (let index = 0; index < 5; index += 1) {
      const startedAt = Date.now();
      const response = await nodeFetch(`${cluster.server}/version`, { ...init, method: 'GET' });
      const header = response.headers.get('date');
      const roundTrip = Date.now() - startedAt;

      if (header) {
        const serverTime = Date.parse(header);
        if (Number.isFinite(serverTime)) {
          best = Math.max(best, serverTime + roundTrip / 2 - Date.now());
        }
      }

      await new Promise((resolve) => setTimeout(resolve, 250));
    }

    // On a correctly synced host the estimate converges to ~0, so only correct
    // when the skew is big enough to be real.
    if (Number.isFinite(best)) {
      clusterClockOffsetMs = Math.abs(best) > 400 ? best : 0;
    }
  } catch {
    // Keep the previous estimate; latency stays best-effort.
  }
}

app.set('etag', false);
app.use(cors());
app.use(express.json({ limit: '1mb' }));
app.use('/api/k8s', (_request, response, next) => {
  response.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate, proxy-revalidate');
  response.setHeader('Pragma', 'no-cache');
  response.setHeader('Expires', '0');
  response.setHeader('Surrogate-Control', 'no-store');
  next();
});
app.use('/api/monitor', (_request, response, next) => {
  response.setHeader('Cache-Control', 'no-store, no-cache, must-revalidate, proxy-revalidate');
  response.setHeader('Pragma', 'no-cache');
  response.setHeader('Expires', '0');
  next();
});

const decisionSchema = z.object({
  task: z.custom<Task>(),
  nodes: z.array(z.any()).optional(),
  strategy: z.enum(['ClassicScheduler', 'LLMScheduler']).default('ClassicScheduler'),
});

const bindingSchema = z.object({
  task: z.custom<Task>(),
  targetNodeId: z.string().min(1),
  score: z.number().optional(),
  strategy: z.enum(['ClassicScheduler', 'LLMScheduler']).default('ClassicScheduler'),
});

const deletePodSchema = z.object({
  taskId: z.string().min(1),
  confirmed: z.literal(true),
});

const burstSchema = z.object({
  count: z.number().int().min(1).max(config.testPodCountLimit).default(10),
});

const hybridScoreSchema = z.object({
  taskId: z.string().min(1),
  nodeName: z.string().min(1).optional(),
});

/**
 * Demo pods are created behind a scheduling gate, so they sit in Pending and
 * the real scheduler ignores them. Releasing the gate is what hands a pod to
 * the scheduler - the page never chooses a node itself.
 */
const releaseQueue: string[] = [];
let releaseTimer: ReturnType<typeof setInterval> | null = null;
/** When each gated pod was released, so latency measures scheduling, not queueing. */
const releaseTimestamps = new Map<string, number>();

function enqueueReleases(podNames: string[]) {
  releaseQueue.push(...podNames);

  if (releaseTimer) return;

  releaseTimer = setInterval(() => {
    void releaseNextPod();
  }, config.demoReleaseIntervalMs);
}

async function releaseNextPod() {
  const name = releaseQueue.shift();

  if (!name) {
    if (releaseTimer) {
      clearInterval(releaseTimer);
      releaseTimer = null;
    }
    return;
  }

  try {
    // The generated client defaults to JSON Patch (application/json-patch+json),
    // so the gate has to be removed with an operation list, not a merge object.
    await callCore('patchNamespacedPod', {
      name,
      namespace: config.namespace,
      body: [{ op: 'remove', path: '/spec/schedulingGates' }],
    });
    releaseTimestamps.set(`${config.namespace}/${name}`, clusterNow());
    broadcast({
      type: 'log',
      message: `放行排队中的 Pod，交由调度器决策: ${name}（队列剩余 ${releaseQueue.length}）`,
      tone: 'info',
    });
    scheduleSnapshotBroadcast('release gate');
  } catch (error) {
    const message = error instanceof Error ? error.message : '未知错误';

    // A pod that already disappeared is not worth a warning.
    if (!/not found|NotFound|404/.test(message)) {
      broadcast({ type: 'log', message: `放行 ${name} 失败: ${message}`, tone: 'warning' });
    }
  }
}

function unwrap<T>(result: T | { body: T }) {
  if (result && typeof result === 'object' && 'body' in result) {
    return (result as { body: T }).body;
  }

  return result as T;
}

function splitTaskId(taskId: string) {
  const [namespace, name] = taskId.split('/');

  if (!namespace || !name) {
    throw new Error(`taskId 必须使用 namespace/name 格式: ${taskId}`);
  }

  return { namespace, name };
}

async function callCore<T>(methodName: string, ...args: unknown[]): Promise<T> {
  const core = clients.core as unknown as Record<string, (...methodArgs: unknown[]) => Promise<T>>;
  const method = core[methodName];

  if (!method) {
    throw new Error(`Kubernetes client 不支持 ${methodName}`);
  }

  return unwrap(await method.apply(clients.core, args));
}

async function listNodes() {
  const nodeList = await callCore<{ items: V1Node[] }>('listNode');
  return nodeList.items ?? [];
}

async function listPods() {
  const podList = await callCore<V1PodList>('listPodForAllNamespaces');
  return podList.items ?? [];
}

async function listNodeUsageMetrics() {
  try {
    const metrics = await clients.metrics.getNodeMetrics();

    if (!metricsAvailable) {
      broadcast({
        type: 'log',
        message: 'Metrics Server 已连接: 节点资源条切换为真实 CPU/内存使用率',
        tone: 'success',
      });
    }

    metricsAvailable = true;
    lastMetricsError = null;
    return mapNodeMetrics(metrics);
  } catch (error) {
    const message = error instanceof Error ? error.message : '未知 Metrics API 错误';

    if (metricsAvailable || lastMetricsError !== message) {
      broadcast({
        type: 'log',
        message: `Metrics Server 不可用，资源条回退为 Pod requests 汇总: ${message}`,
        tone: 'warning',
      });
    }

    metricsAvailable = false;
    lastMetricsError = message;
    return mapNodeMetrics();
  }
}

async function readPod(namespace: string, name: string) {
  return callCore<V1Pod>('readNamespacedPod', { name, namespace });
}

function parsePodLimitPerNode(value: unknown) {
  if (value === undefined) {
    return defaultPodLimitPerNode;
  }

  const rawValue = Array.isArray(value) ? value[0] : value;
  if (rawValue === 'all' || rawValue === '-1') {
    return -1;
  }

  const parsed = Number(rawValue);
  if (!Number.isFinite(parsed)) {
    return defaultPodLimitPerNode;
  }

  return Math.max(0, Math.min(maxPodLimitPerNode, Math.floor(parsed)));
}

async function loadSnapshot(podLimitPerNode = defaultPodLimitPerNode): Promise<K8sSnapshot> {
  const [nodes, pods, usageByNode] = await Promise.all([listNodes(), listPods(), listNodeUsageMetrics()]);
  lastState = { nodes, pods, loadedAt: Date.now() };
  return buildSnapshot(nodes, pods, config.schedulerName, usageByNode, { podLimitPerNode });
}

async function currentSnapshot(podLimitPerNode = defaultPodLimitPerNode, options: { force?: boolean } = {}): Promise<K8sSnapshot> {
  const now = Date.now();

  if (
    !options.force &&
    snapshotCache &&
    snapshotCache.podLimitPerNode === podLimitPerNode &&
    now - snapshotCache.createdAt < snapshotCacheTtlMs
  ) {
    return snapshotCache.snapshot;
  }

  if (!options.force && snapshotInFlight?.podLimitPerNode === podLimitPerNode) {
    return snapshotInFlight.promise;
  }

  const promise = loadSnapshot(podLimitPerNode).then((snapshot) => {
    snapshotCache = {
      podLimitPerNode,
      snapshot,
      createdAt: Date.now(),
    };
    return snapshot;
  });

  snapshotInFlight = { podLimitPerNode, promise };

  try {
    return await promise;
  } finally {
    if (snapshotInFlight?.promise === promise) {
      snapshotInFlight = null;
    }
  }
}

async function broadcastSnapshot() {
  const snapshot = await currentSnapshot(defaultPodLimitPerNode, { force: true });

  detectScheduled();
  void sweepFinishedDemoPods();

  broadcast({
    type: 'snapshot',
    nodes: snapshot.nodes,
    pendingQueue: snapshot.pendingQueue,
    failedTasks: snapshot.failedTasks,
    recentScheduled: [...recentScheduled],
    recentFinalScores: schedulerLogWatcher.recent(),
    serverNow: clusterNow(),
  });
  return snapshot;
}

/**
 * Reads the StrategicIntent ConfigMap that the real scheduler loads.
 * Invalid or unreadable documents keep the last valid configuration, mirroring
 * the plugin's own reload semantics.
 */
async function refreshIntent(options: { silent?: boolean } = {}) {
  try {
    const configMap = await callCore<V1ConfigMap>('readNamespacedConfigMap', {
      name: config.intentName,
      namespace: config.intentNamespace,
    });
    const raw = configMap.data?.['strategic_intent.yaml'];

    if (!raw) {
      throw new IntentParseError('ConfigMap 缺少 strategic_intent.yaml');
    }

    const parsed = parseIntent(raw);
    const changed = intentDoc?.hash !== parsed.hash;

    intentDoc = parsed;
    intentError = null;
    intentLoadedAt = Date.now();

    if (changed && !options.silent) {
      broadcast({
        type: 'log',
        message: `HybridScore intent 已加载: sha256=${parsed.hash.slice(0, 12)} (${Object.keys(parsed.profiles).length} profiles)`,
        tone: 'success',
      });
    }
  } catch (error) {
    const message = error instanceof Error ? error.message : '未知错误';

    if (intentError !== message) {
      broadcast({
        type: 'log',
        message: intentDoc
          ? `HybridScore intent 更新被拒绝，沿用上一版: ${message}`
          : `HybridScore intent 读取失败: ${message}`,
        tone: intentDoc ? 'warning' : 'error',
      });
    }

    intentError = message;
  }
}

/**
 * Mirror of the HybridScore plugin for one node. The pod that was just bound is
 * removed from the node state so the projection matches the scheduler's own
 * "requested + incoming pod" view rather than double counting it.
 */
function breakdownForPod(pod: V1Pod, nodeName: string) {
  const input = scoringInput(pod);

  if (!intentDoc || !lastState) {
    return {
      profile: input.profile,
      intentSha256: intentDoc?.hash ?? '',
      score: { total: 0, components: [] },
    };
  }

  const id = podId(pod);
  const mirrorNodes = buildMirrorNodes(
    lastState.nodes,
    lastState.pods.filter((item) => podId(item) !== id),
  );
  const breakdown = scorePodOnNode(input, nodeName, mirrorNodes, intentDoc);

  return {
    profile: input.profile,
    intentSha256: intentDoc.hash,
    score: { total: breakdown.total, components: breakdown.components },
  };
}

/**
 * Emits `scheduled` for pods the external scheduler has just bound.
 *
 * A pending-queue diff cannot work here: the real scheduler binds within
 * milliseconds, so a pod often goes Pending -> Bound between two snapshots and
 * never appears in the queue at all. Instead every pod carrying our
 * schedulerName that is bound and not yet reported counts as a fresh binding.
 * The first pass only adopts the existing state so a reconnect does not replay
 * history.
 */
function detectScheduled() {
  const bound = (lastState?.pods ?? []).filter(
    (pod) => pod.spec?.schedulerName === config.schedulerName && pod.spec?.nodeName,
  );

  if (knownBoundPods === null) {
    knownBoundPods = new Set(bound.map((pod) => podId(pod)));
    console.log(`[detect] adopted ${knownBoundPods.size} already-bound pods at startup`);
    return;
  }

  let emitted = 0;

  for (const pod of bound) {
    const id = podId(pod);
    if (knownBoundPods.has(id) || pod.metadata?.deletionTimestamp) continue;

    const nodeName = pod.spec?.nodeName ?? '';
    const detail = breakdownForPod(pod, nodeName);
    const scheduledAt = clusterNow();
    // Gated pods spend time queued before the scheduler ever sees them, so the
    // meaningful baseline is the moment the gate was released.
    const releasedAt = releaseTimestamps.get(id);
    releaseTimestamps.delete(id);
    const baseline = releasedAt ?? pod.metadata?.creationTimestamp?.getTime() ?? scheduledAt;
    const payload: ScheduledPayload = {
      id: `${id}@${scheduledAt}`,
      task: mapPodToTask(pod),
      nodeName,
      scheduledAt,
      latencyMs: Math.max(0, scheduledAt - baseline),
      profile: detail.profile,
      intentSha256: detail.intentSha256,
      score: detail.score,
    };

    recentScheduled.push(payload);
    while (recentScheduled.length > recentScheduledLimit) recentScheduled.shift();
    recentBinds.set(id, nodeName);
    while (recentBinds.size > 200) {
      const oldest = recentBinds.keys().next().value;
      if (oldest === undefined) break;
      recentBinds.delete(oldest);
    }

    broadcast({ type: 'scheduled', ...payload });
    emitted += 1;
  }

  knownBoundPods = new Set(bound.map((pod) => podId(pod)));

  if (emitted > 0) {
    console.log(`[detect] emitted ${emitted} scheduled events (sse clients=${eventClientCount()})`);
  }
}

function scheduleSnapshotBroadcast(reason: string, delayMs = 1000) {
  if (snapshotBroadcastTimer) {
    return;
  }

  snapshotBroadcastTimer = setTimeout(() => {
    snapshotBroadcastTimer = null;
    void broadcastSnapshot().catch((error: unknown) => {
      const message = error instanceof Error ? error.message : '未知错误';
      broadcast({
        type: 'log',
        message: `snapshot 刷新失败 (${reason}): ${message}`,
        tone: 'warning',
      });
    });
  }, delayMs);
}

async function createBinding(namespace: string, podName: string, nodeName: string) {
  const binding: V1Binding = {
    apiVersion: 'v1',
    kind: 'Binding',
    metadata: {
      name: podName,
      namespace,
    },
    target: {
      apiVersion: 'v1',
      kind: 'Node',
      name: nodeName,
    },
  };

  const core = clients.core as unknown as Record<string, (...methodArgs: unknown[]) => Promise<unknown>>;

  if (core.createNamespacedPodBinding) {
    await core.createNamespacedPodBinding({ name: podName, namespace, body: binding });
    return;
  }

  if (core.createNamespacedBinding) {
    await core.createNamespacedBinding({ namespace, body: binding });
    return;
  }

  throw new Error('Kubernetes client 不支持 Pod Binding API');
}

function assertPodSchedulable(pod: V1Pod) {
  if (pod.spec?.schedulerName !== config.schedulerName) {
    throw new Error(`Pod schedulerName 不是 ${config.schedulerName}`);
  }

  if (pod.spec?.nodeName) {
    throw new Error(`Pod 已经绑定到 ${pod.spec.nodeName}`);
  }

  if (pod.metadata?.deletionTimestamp) {
    throw new Error('Pod 正在删除中');
  }
}

function testPodName() {
  return `demo-pod-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

/**
 * Demo workload taken from the Experiment A runner: CPU pods loop ffmpeg, memory
 * pods allocate 3 GiB of tmpfs. Both carry an explicit profile label so the
 * intent decides their weights, and both use the preloaded image with
 * imagePullPolicy Never so no registry access is required.
 */
function createTestPod(name: string, index: number): V1Pod {
  return buildDemoPod(name, index, { gated: true, unschedulable: false });
}

interface DemoPodOptions {
  /** Held behind a scheduling gate so it genuinely queues before being released. */
  gated: boolean;
  /** Oversized request that the real scheduler will refuse to place. */
  unschedulable: boolean;
}

function buildDemoPod(name: string, index: number, options: DemoPodOptions): V1Pod {
  const isMemory = index % 2 === 1;
  const profile = isMemory ? 'memory-intensive' : 'cpu-intensive';
  const oversized = options.unschedulable;
  const container: V1Container = isMemory
    ? {
        name: 'load',
        image: config.testPodImage,
        imagePullPolicy: 'Never',
        command: ['/bin/bash', '-c'],
        args: [
          'set -e; dd if=/dev/zero of=/memory/load.bin bs=1M count=3072 status=none; touch /memory/ready; while true; do sleep 3600; done',
        ],
        resources: {
          requests: oversized ? { cpu: '400', memory: '3000Gi' } : { cpu: '100m', memory: '4Gi' },
          limits: oversized ? { cpu: '400', memory: '3000Gi' } : { cpu: '500m', memory: '5Gi' },
        },
        volumeMounts: [{ name: 'memory', mountPath: '/memory' }],
        readinessProbe: { exec: { command: ['test', '-f', '/memory/ready'] }, periodSeconds: 1 },
      }
    : {
        name: 'load',
        image: config.testPodImage,
        imagePullPolicy: 'Never',
        workingDir: '/tmp/workdir',
        command: ['/bin/bash', '-c'],
        args: [
          'set -e; test -s input.mp4; command -v ffmpeg; while true; do ffmpeg -nostdin -y -i input.mp4 -threads 1 -vf scale=160:90 -f null /dev/null >/dev/null 2>&1; done',
        ],
        resources: {
          requests: oversized ? { cpu: '400', memory: '3000Gi' } : { cpu: '500m', memory: '256Mi' },
          limits: oversized ? { cpu: '400', memory: '3000Gi' } : { cpu: '1', memory: '1Gi' },
        },
      };

  return {
    apiVersion: 'v1',
    kind: 'Pod',
    metadata: {
      name,
      namespace: config.namespace,
      labels: {
        'hybrid-scheduler.io/profile': profile,
        'scheduler-demo/workload': isMemory ? 'memory' : 'cpu',
        [MANAGED_LABEL]: MANAGED_LABEL_VALUE,
        ...(oversized ? { 'scheduler-demo/expectation': 'unschedulable' } : {}),
      },
    },
    spec: {
      schedulerName: config.schedulerName,
      restartPolicy: 'Never',
      activeDeadlineSeconds: 600,
      terminationGracePeriodSeconds: 2,
      ...(options.gated ? { schedulingGates: [{ name: config.demoGateName }] } : {}),
      // An empty key with operator Exists matches every taint of that effect, so
      // no NoSchedule reservation keeps a demo pod off a node. NoExecute is left
      // alone, which keeps the normal eviction behaviour for unhealthy nodes.
      tolerations: config.demoTolerateNoScheduleTaints ? [{ operator: 'Exists', effect: 'NoSchedule' }] : [],
      // Optional hard exclusion; empty for no restriction at all.
      ...(config.demoExcludeNode
        ? {
            affinity: {
              nodeAffinity: {
                requiredDuringSchedulingIgnoredDuringExecution: {
                  nodeSelectorTerms: [
                    {
                      matchExpressions: [
                        {
                          key: 'kubernetes.io/hostname',
                          operator: 'NotIn',
                          values: [config.demoExcludeNode],
                        },
                      ],
                    },
                  ],
                },
              },
            },
          }
        : {}),
      containers: [container],
      ...(isMemory
        ? { volumes: [{ name: 'memory', emptyDir: { medium: 'Memory', sizeLimit: '4Gi' } }] }
        : {}),
    },
  };
}

async function startWatch(path: string, label: string) {
  const begin = async () => {
    try {
      if (label === 'pods') {
        // 首次建立 watch 时 API Server 会把全量 Pod 当成 ADDED 推一遍，
        // 这个集群有一万多个 Pod，那批事件没有任何信息量。
        podWatchPrimingUntil = Date.now() + POD_WATCH_PRIMING_MS;
      }

      await clients.watch.watch(
        path,
        {},
        async (phase, apiObj) => {
          // A kubelet status report lands every few minutes per node even when
          // nothing the page shows has changed, so node events are filtered by
          // content before they cost a log line and a snapshot refresh.
          if (label === 'nodes') {
            if (!isMeaningfulNodeEvent(phase, apiObj as V1Node)) {
              return;
            }

            logWatchPhase(label, phase);
          } else {
            // A burst of demo pods produces dozens of Pod events within seconds.
            // Printing each one buries the scheduling lines the page exists to
            // show, so they are counted and reported as a periodic summary.
            countPodWatchEvent(phase);
          }

          scheduleSnapshotBroadcast(`watch ${label}`);
        },
        (error) => {
          if (error) {
            broadcast({
              type: 'log',
              message: `K8s watch ${label} 中断: ${error.message}`,
              tone: 'warning',
            });
          }
          windowlessTimeout(begin, 3000);
        },
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : '未知错误';
      broadcast({
        type: 'log',
        message: `K8s watch ${label} 启动失败: ${message}`,
        tone: 'error',
      });
      windowlessTimeout(begin, 5000);
    }
  };

  await begin();
}

const lastWatchLog = new Map<string, number>();

/** Last content signature per node, used to drop heartbeat-only updates. */
const lastNodeSignature = new Map<string, string>();

/**
 * True when a node event is worth a log line and a snapshot refresh. A node's
 * periodic heartbeat changes nothing but its condition timestamps, so those
 * updates are dropped. Anything else, including a node joining or leaving, is
 * surfaced.
 */
function isMeaningfulNodeEvent(phase: string, node: V1Node): boolean {
  const name = node.metadata?.name;

  if (!name) {
    return true;
  }

  if (phase === 'DELETED') {
    lastNodeSignature.delete(name);
    return true;
  }

  const signature = nodeContentSignature(node);

  if (signature === null) {
    return true;
  }

  const previous = lastNodeSignature.get(name);
  lastNodeSignature.set(name, signature);

  return phase !== 'MODIFIED' || previous !== signature;
}

function logWatchPhase(label: string, phase: string) {
  const key = `${label}:${phase}`;
  const now = Date.now();
  const previous = lastWatchLog.get(key) ?? 0;
  const quietMs = phase === 'MODIFIED' ? 5000 : 1000;

  if (now - previous < quietMs) return;

  lastWatchLog.set(key, now);
  broadcast({
    type: 'log',
    message: `K8s watch ${label}: ${phase}`,
    tone: 'muted',
  });
}

/** Pending Pod event counts, flushed as one summary line per interval. */
const podWatchEventCounts = new Map<string, number>();
/** How often the Pod event summary is flushed. */
const POD_WATCH_SUMMARY_MS = 10000;
/** Events delivered while the watch builds its initial list are ignored. */
const POD_WATCH_PRIMING_MS = 5000;
let podWatchPrimingUntil = 0;

function countPodWatchEvent(phase: string) {
  // MODIFIED is usually a noisy kubelet status update. It still triggers the
  // snapshot refresh above, but is intentionally omitted from the user log.
  if (phase === 'MODIFIED') {
    return;
  }

  if (Date.now() < podWatchPrimingUntil) {
    return;
  }

  podWatchEventCounts.set(phase, (podWatchEventCounts.get(phase) ?? 0) + 1);
}

function startPodWatchSummary() {
  setInterval(() => {
    if (podWatchEventCounts.size === 0) {
      return;
    }

    const detail = [...podWatchEventCounts.entries()]
      .map(([phase, count]) => `${phase} ${count}`)
      .join(' / ');
    const total = [...podWatchEventCounts.values()].reduce((sum, count) => sum + count, 0);
    podWatchEventCounts.clear();

    broadcast({
      type: 'log',
      message: `K8s watch pods 汇总: ${total} 次事件（${detail}）`,
      tone: 'muted',
    });
  }, POD_WATCH_SUMMARY_MS);
}

function windowlessTimeout(callback: () => void, ms: number) {
  setTimeout(callback, ms);
}

async function refreshPrometheusHealth() {
  try {
    await prometheusClient.query('vector(1)', Math.floor(Date.now() / 1000));
    prometheusAvailable = true;
    lastPrometheusError = null;
  } catch (error) {
    prometheusAvailable = false;
    lastPrometheusError = error instanceof Error ? error.message : 'Prometheus health check failed';
  }
}

app.get('/healthz', (_request, response) => {
  response.json({
    ok: true,
    namespace: config.namespace,
    schedulerName: config.schedulerName,
    schedulerOwner: config.schedulerOwner,
    intentSha256: intentDoc?.hash ?? null,
    intentError,
    metricsAvailable,
    lastMetricsError,
    prometheusAvailable,
    lastPrometheusError,
  });
});

app.get('/api/monitor/dashboard', async (request, response, next) => {
  try {
    const query = parseMonitorQuery(request.query);
    const dashboard = await monitorDashboardService.get(query);
    prometheusAvailable = true;
    lastPrometheusError = null;
    response.json(dashboard);
  } catch (error) {
    if (error instanceof z.ZodError) {
      next(error);
      return;
    }

    const message = error instanceof Error ? error.message : '未知错误';
    prometheusAvailable = false;
    lastPrometheusError = message;
    response.status(503).send(`Prometheus 暂时不可用: ${message}`);
  }
});

app.get('/api/k8s/snapshot', async (request, response, next) => {
  try {
    response.json(await currentSnapshot(parsePodLimitPerNode(request.query.podLimitPerNode)));
  } catch (error) {
    next(error);
  }
});

app.get('/api/k8s/events', async (request, response, next) => {
  try {
    const shouldSendInitialSnapshot = request.query.initial !== 'false';

    response.setHeader('Content-Type', 'text/event-stream');
    response.setHeader('Cache-Control', 'no-cache');
    response.setHeader('Connection', 'keep-alive');
    response.setHeader('X-Accel-Buffering', 'no');
    response.flushHeaders?.();
    sendComment(response, 'connected');

    addEventClient(response);

    if (shouldSendInitialSnapshot) {
      const snapshot = await currentSnapshot();
      sendEvent(response, {
        type: 'snapshot',
        nodes: snapshot.nodes,
        pendingQueue: snapshot.pendingQueue,
        failedTasks: snapshot.failedTasks,
        recentScheduled: [...recentScheduled],
        recentFinalScores: schedulerLogWatcher.recent(),
        serverNow: clusterNow(),
      });
    }

    const heartbeat = setInterval(() => {
      sendComment(response, 'heartbeat');
    }, 10000);

    request.on('close', () => {
      clearInterval(heartbeat);
      removeEventClient(response);
      response.end();
    });
  } catch (error) {
    next(error);
  }
});

app.post('/api/k8s/scheduler/decisions', async (request, response, next) => {
  try {
    const payload = decisionSchema.parse(request.body);
    const snapshot = await currentSnapshot();
    response.json(decideTargetNode(payload.task, snapshot.nodes, payload.strategy as SchedulerStrategy));
  } catch (error) {
    next(error);
  }
});

app.post('/api/k8s/bindings', async (request, response, next) => {
  try {
    if (config.schedulerOwner === 'external') {
      response
        .status(409)
        .send(`绑定由外部调度器 ${config.schedulerName} 负责，代理处于旁观模式，不再执行 Binding API`);
      return;
    }

    const payload = bindingSchema.parse(request.body);
    const { namespace, name } = splitTaskId(payload.task.id);
    const pod = await readPod(namespace, name);

    assertPodSchedulable(pod);
    await createBinding(namespace, name, payload.targetNodeId);

    broadcast({
      type: 'log',
      message: `真实绑定完成: ${payload.task.name} -> ${payload.targetNodeId}`,
      tone: 'success',
    });

    const snapshot = await broadcastSnapshot();
    response.json({ nodes: snapshot.nodes });
  } catch (error) {
    next(error);
  }
});

app.post('/api/k8s/pods/delete', async (request, response, next) => {
  try {
    const payload = deletePodSchema.parse(request.body);
    const { namespace, name } = splitTaskId(payload.taskId);

    // Only pods this demo created may be deleted; everything else in the
    // cluster stays read-only for this page.
    const pod = await readPod(namespace, name);

    if (!isManagedPod(pod)) {
      response
        .status(403)
        .send(
          `只允许删除本页面创建的测试 Pod（缺少 ${MANAGED_LABEL}=${MANAGED_LABEL_VALUE} 标签）: ${payload.taskId}`,
        );
      return;
    }

    await callCore('deleteNamespacedPod', { name, namespace });

    broadcast({
      type: 'log',
      message: `已删除真实 Pod: ${payload.taskId}`,
      tone: 'muted',
    });

    const snapshot = await broadcastSnapshot();
    response.json({ nodes: snapshot.nodes });
  } catch (error) {
    next(error);
  }
});

/**
 * Deletes already requested for a finished demo Pod. The snapshot the sweep
 * reads is only refreshed every few seconds, so without this a Pod that has
 * already been deleted would be requested again and log a 404.
 */
const demoPodDeleteRequests = new Map<string, number>();

/**
 * Removes demo pods shortly after the kubelet kills them. A demo pod runs a loop
 * that never exits and carries activeDeadlineSeconds, so it always ends by being
 * killed. Once that happens the pod has done its job and no longer belongs on the
 * node card, so the proxy deletes it rather than leaving rows of Failed pods.
 *
 * Runs off the snapshot the proxy already fetches, so it costs no extra API
 * calls. Pods that have not finished yet are left alone.
 */
async function sweepFinishedDemoPods() {
  const graceMs = config.demoPodTerminalGraceSeconds * 1000;

  if (!Number.isFinite(graceMs) || graceMs < 0) {
    return;
  }

  const pods = lastState?.pods ?? [];
  const liveNames = new Set(pods.map((pod) => pod.metadata?.name ?? '').filter(Boolean));

  // A requested delete that the snapshot no longer shows has taken effect.
  for (const name of [...demoPodDeleteRequests.keys()]) {
    if (!liveNames.has(name)) {
      demoPodDeleteRequests.delete(name);
    }
  }

  const now = Date.now();
  const expired = pods.filter((pod) => {
    const name = pod.metadata?.name;

    if (!name || !isManagedPod(pod) || pod.metadata?.deletionTimestamp) {
      return false;
    }

    if (pod.metadata?.namespace !== config.namespace || demoPodDeleteRequests.has(name)) {
      return false;
    }

    const finishedAt = terminalTimestamp(pod);
    return finishedAt !== null && now - finishedAt >= graceMs;
  });

  if (expired.length === 0) {
    return;
  }

  let removed = 0;

  await Promise.all(
    expired.map(async (pod) => {
      const name = pod.metadata?.name ?? '';
      demoPodDeleteRequests.set(name, Date.now());

      try {
        await callCore('deleteNamespacedPod', { name, namespace: config.namespace });
        removed += 1;
      } catch (error: unknown) {
        const { notFound, message } = describeK8sError(error);

        // Already gone is the state we wanted, not a failure.
        if (notFound) {
          removed += 1;
          return;
        }

        // Let the next sweep retry a genuine failure.
        demoPodDeleteRequests.delete(name);
        console.error(`[cleanup] failed to delete ${name}: ${message}`);
        broadcast({
          type: 'log',
          message: `自动移除测试 Pod 失败 ${name}: ${message}`,
          tone: 'warning',
        });
      }
    }),
  );

  if (removed === 0) {
    return;
  }

  console.log(
    `[cleanup] removed ${removed} finished demo pods ${config.demoPodTerminalGraceSeconds}s after they ended`,
  );
  broadcast({
    type: 'log',
    message: `已自动移除 ${removed} 个结束的测试 Pod`,
    tone: 'muted',
  });

  scheduleSnapshotBroadcast('测试 Pod 自动清理');
}

app.post('/api/k8s/tasks/burst', async (request, response, next) => {
  try {
    const payload = burstSchema.parse(request.body);
    const unschedulableCount = Math.min(Math.max(config.demoUnschedulablePerBurst, 0), payload.count);
    const created: V1Pod[] = [];

    // Unschedulable pods never resolve on their own, so replace the previous
    // batch instead of letting them pile up in the failed panel.
    if (unschedulableCount > 0) {
      const previous = await callCore<{ items: V1Pod[] }>('listNamespacedPod', {
        namespace: config.namespace,
        labelSelector: 'scheduler-demo/expectation=unschedulable',
      });

      await Promise.all(
        (previous.items ?? []).map((pod) =>
          callCore('deleteNamespacedPod', { name: pod.metadata?.name, namespace: config.namespace }).catch(() => undefined),
        ),
      );
    }

    for (let index = 0; index < payload.count; index += 1) {
      // The last few pods of every burst request more than the cluster can ever
      // offer, so the real scheduler reports them Unschedulable.
      const unschedulable = index >= payload.count - unschedulableCount;
      const pod = await callCore<V1Pod>('createNamespacedPod', {
        namespace: config.namespace,
        body: buildDemoPod(testPodName(), index, { gated: !unschedulable, unschedulable }),
      });

      created.push(pod);
    }

    const gated = created.filter((pod) => pod.spec?.schedulingGates?.length);
    enqueueReleases(gated.map((pod) => pod.metadata?.name ?? '').filter(Boolean));

    const snapshot = await broadcastSnapshot();

    broadcast({
      type: 'log',
      message: `已创建 ${payload.count} 个真实测试 Pod（${gated.length} 个进入排队${
        unschedulableCount > 0 ? `，${unschedulableCount} 个预期不可调度` : ''
      }）`,
      tone: 'warning',
    });

    response.json({
      tasks: snapshot.pendingQueue.filter((task) => created.some((pod) => `${config.namespace}/${pod.metadata?.name}` === task.id)),
      created: created.map((pod) => `${config.namespace}/${pod.metadata?.name ?? 'unknown'}`),
    });
  } catch (error) {
    next(error);
  }
});

app.get('/api/k8s/intent', (_request, response) => {
  response.json({
    sha256: intentDoc?.hash ?? null,
    apiVersion: intentDoc?.apiVersion ?? null,
    kind: intentDoc?.kind ?? null,
    fallbackProfile: intentDoc?.fallbackProfile ?? null,
    profiles: intentDoc?.profiles ?? {},
    loadedAt: intentLoadedAt || null,
    error: intentError,
  });
});

app.post('/api/k8s/hybridscore', async (request, response, next) => {
  try {
    const payload = hybridScoreSchema.parse(request.body);
    await currentSnapshot();

    const pod = lastState?.pods.find((item) => podId(item) === payload.taskId);

    if (!pod) {
      response.status(404).send(`未找到 Pod: ${payload.taskId}`);
      return;
    }

    const nodeName = payload.nodeName ?? pod.spec?.nodeName;

    if (!nodeName) {
      response.status(409).send(`Pod 尚未绑定，无法给出选中节点的拆解: ${payload.taskId}`);
      return;
    }

    const input = scoringInput(pod);
    const detail = breakdownForPod(pod, nodeName);
    const candidates =
      intentDoc && lastState
        ? scoreCandidates(
            input,
            buildMirrorNodes(
              lastState.nodes,
              lastState.pods.filter((item) => podId(item) !== payload.taskId),
            ).filter((node) => canFit(input, node)),
            intentDoc,
          )
        : [];

    response.json({
      taskId: payload.taskId,
      nodeName,
      profile: detail.profile,
      intentSha256: detail.intentSha256,
      score: detail.score,
      candidates: candidates.map((candidate) => ({ nodeId: candidate.nodeId, total: candidate.total })),
    });
  } catch (error) {
    next(error);
  }
});

app.use((error: unknown, _request: express.Request, response: express.Response, _next: express.NextFunction) => {
  const status = error instanceof z.ZodError ? 400 : 500;
  const message = error instanceof Error ? error.message : '未知错误';

  response.status(status).send(message);
});

app.listen(config.port, () => {
  console.log(`k8s-scheduler-api listening on :${config.port}`);
  console.log(`namespace=${config.namespace} schedulerName=${config.schedulerName}`);
  console.log(`schedulerOwner=${config.schedulerOwner}`);
  console.log(`intent=${config.intentNamespace}/${config.intentName}`);
  console.log(`metricsPollIntervalMs=${config.metricsPollIntervalMs}`);
  console.log(`demoPodTerminalGraceSeconds=${config.demoPodTerminalGraceSeconds}`);
  console.log(`demoReleaseIntervalMs=${config.demoReleaseIntervalMs}`);

  void refreshIntent();
  setInterval(() => {
    void refreshIntent();
  }, intentPollIntervalMs);

  void syncClusterClock();
  setInterval(() => {
    void syncClusterClock();
  }, 300000);

  schedulerLogWatcher.start();
  void refreshPrometheusHealth();
  setInterval(() => {
    void refreshPrometheusHealth();
  }, 30000);
  console.log('schedulerLogWatcher started: reading kube-system scheduler logs for -v=10 score lines');

  console.log(`finished demo pods are removed ${config.demoPodTerminalGraceSeconds}s after they end`);

  startPodWatchSummary();
  void startWatch('/api/v1/pods', 'pods');
  void startWatch('/api/v1/nodes', 'nodes');

  if (config.metricsPollIntervalMs > 0) {
    setInterval(() => {
      void broadcastSnapshot().catch((error: unknown) => {
        const message = error instanceof Error ? error.message : '未知错误';
        broadcast({
          type: 'log',
          message: `metrics snapshot 刷新失败: ${message}`,
          tone: 'warning',
        });
      });
    }, config.metricsPollIntervalMs);
  }
});
