import type { V1Node, V1Pod } from '@kubernetes/client-node';
import type { NodeUsageMap } from './metrics.js';
import { parseCpu, parseMemoryGiB } from './quantity.js';
import type { ClusterNode, FailedTask, K8sSnapshot, Priority, ScheduledPod, Task } from './types.js';

export interface SnapshotOptions {
  podLimitPerNode?: number;
}

/** Label identifying pods this demo created; only those may be deleted. */
export const MANAGED_LABEL = 'scheduler-demo/source';
export const MANAGED_LABEL_VALUE = 'k8s-scheduler-api';

export function isManagedPod(pod: V1Pod) {
  return pod.metadata?.labels?.[MANAGED_LABEL] === MANAGED_LABEL_VALUE;
}

/**
 * Everything about a node except the fields the kubelet rewrites on every
 * periodic status report. The page never reads those, so two reports that only
 * differ in them describe the same node.
 */
export function nodeContentSignature(node: V1Node): string | null {
  if (!node.metadata?.name) {
    return null;
  }

  const copy = structuredClone(node) as V1Node;

  if (copy.metadata) {
    delete copy.metadata.resourceVersion;
    delete copy.metadata.managedFields;
  }

  for (const condition of copy.status?.conditions ?? []) {
    delete condition.lastHeartbeatTime;
  }

  return JSON.stringify(copy);
}

/**
 * When a pod reached its terminal phase, or null while it is still running.
 * Pods have no finishedAt of their own, so this takes the last container that
 * stopped and falls back to the start time.
 */
export function terminalTimestamp(pod: V1Pod): number | null {
  const phase = pod.status?.phase;

  if (phase !== 'Succeeded' && phase !== 'Failed') {
    return null;
  }

  const finished = (pod.status?.containerStatuses ?? [])
    .map((status) => status.state?.terminated?.finishedAt)
    .filter((value): value is Date => value instanceof Date)
    .map((value) => value.getTime());

  if (finished.length > 0) {
    return Math.max(...finished);
  }

  return pod.status?.startTime?.getTime() ?? pod.metadata?.creationTimestamp?.getTime() ?? null;
}

function getLabels(metadata?: { labels?: Record<string, string> }) {
  return metadata?.labels ?? {};
}

export function podId(pod: V1Pod) {
  return `${pod.metadata?.namespace ?? 'default'}/${pod.metadata?.name ?? pod.metadata?.uid ?? 'unknown'}`;
}

function firstContainerImage(pod: V1Pod) {
  return pod.spec?.containers?.[0]?.image ?? 'unknown';
}

function requestedResources(pod: V1Pod) {
  return (pod.spec?.containers ?? []).reduce(
    (sum, container) => {
      const requests = container.resources?.requests ?? {};
      return {
        cpu: sum.cpu + parseCpu(requests.cpu),
        mem: sum.mem + parseMemoryGiB(requests.memory),
      };
    },
    { cpu: 0, mem: 0 },
  );
}

function priorityFromPod(pod: V1Pod): Priority {
  const priority = pod.spec?.priority ?? 0;
  if (priority >= 100000) return 'high';
  if (priority < 0) return 'low';
  return 'normal';
}

export function mapPodToTask(pod: V1Pod): Task {
  const resources = requestedResources(pod);

  return {
    id: podId(pod),
    name: pod.metadata?.name ?? pod.metadata?.uid ?? 'unknown-pod',
    reqCpu: resources.cpu,
    reqMem: resources.mem,
    createdAt: pod.metadata?.creationTimestamp?.getTime() ?? Date.now(),
    image: firstContainerImage(pod),
    priority: priorityFromPod(pod),
  };
}

export function isPendingForScheduler(pod: V1Pod, schedulerName: string) {
  return (
    pod.status?.phase === 'Pending' &&
    !pod.spec?.nodeName &&
    pod.spec?.schedulerName === schedulerName &&
    pod.metadata?.deletionTimestamp === undefined
  );
}

/**
 * True when the real scheduler has already given up on this pod. The reason
 * comes straight from the scheduler's own PodScheduled condition, e.g.
 * "0/7 nodes are available: 5 Insufficient cpu, ...".
 */
export function unschedulableReason(pod: V1Pod): string | null {
  const condition = (pod.status?.conditions ?? []).find((item) => item.type === 'PodScheduled');

  if (!condition || condition.status !== 'False' || condition.reason !== 'Unschedulable') {
    return null;
  }

  return (condition.message ?? 'Unschedulable').split('. preemption:')[0].trim();
}

function mapPodToScheduledPod(pod: V1Pod): ScheduledPod {
  return {
    ...mapPodToTask(pod),
    boundAt: pod.status?.startTime?.getTime() ?? pod.metadata?.creationTimestamp?.getTime() ?? Date.now(),
    managed: isManagedPod(pod),
  };
}

function nodeRole(node: V1Node) {
  const labels = getLabels(node.metadata);
  const roleLabel = Object.keys(labels).find((label) => label.startsWith('node-role.kubernetes.io/'));
  if (!roleLabel) return labels['kubernetes.io/role'] ?? 'worker';
  return roleLabel.replace('node-role.kubernetes.io/', '') || 'worker';
}

function groupPodsByNode(pods: V1Pod[]) {
  const grouped = new Map<string, V1Pod[]>();

  for (const pod of pods) {
    const nodeName = pod.spec?.nodeName;
    if (!nodeName) continue;

    const current = grouped.get(nodeName) ?? [];
    current.push(pod);
    grouped.set(nodeName, current);
  }

  return grouped;
}

export function mapNodesAndPods(
  nodes: V1Node[],
  pods: V1Pod[],
  usageByNode: NodeUsageMap = new Map(),
  options: SnapshotOptions = {},
): ClusterNode[] {
  const podsByNode = groupPodsByNode(pods);
  const podLimitPerNode = options.podLimitPerNode;

  return nodes.map((node) => {
    const nodeName = node.metadata?.name ?? 'unknown-node';
    const residentPods = podsByNode.get(nodeName) ?? [];
    const visiblePods =
      podLimitPerNode === undefined || podLimitPerNode < 0 ? residentPods : residentPods.slice(0, podLimitPerNode);
    const used = residentPods.reduce(
      (sum, pod) => {
        const resources = requestedResources(pod);
        return {
          cpu: sum.cpu + resources.cpu,
          mem: sum.mem + resources.mem,
        };
      },
      { cpu: 0, mem: 0 },
    );

    const labels = getLabels(node.metadata);
    const observed = usageByNode.get(nodeName);

    return {
      id: nodeName,
      name: nodeName,
      zone: labels['topology.kubernetes.io/zone'] ?? labels['failure-domain.beta.kubernetes.io/zone'] ?? 'unknown',
      role: nodeRole(node),
      capacityCpu: parseCpu(node.status?.allocatable?.cpu ?? node.status?.capacity?.cpu),
      capacityMem: parseMemoryGiB(node.status?.allocatable?.memory ?? node.status?.capacity?.memory),
      observedCpu: observed?.cpu,
      observedMem: observed?.mem,
      observedAt: observed?.observedAt,
      metricsSource: observed ? 'metrics-server' : undefined,
      usedCpu: used.cpu,
      usedMem: used.mem,
      podCount: residentPods.length,
      pods: visiblePods.map(mapPodToScheduledPod),
    };
  });
}

export function buildSnapshot(
  nodes: V1Node[],
  pods: V1Pod[],
  schedulerName: string,
  usageByNode: NodeUsageMap = new Map(),
  options: SnapshotOptions = {},
): K8sSnapshot {
  const pending = pods.filter((pod) => isPendingForScheduler(pod, schedulerName));
  const failedTasks: FailedTask[] = pending.flatMap((pod) => {
    const reason = unschedulableReason(pod);

    return reason
      ? [{ ...mapPodToTask(pod), failedAt: Date.now(), reason }]
      : [];
  });
  const unschedulableIds = new Set(failedTasks.map((task) => task.id));

  return {
    nodes: mapNodesAndPods(nodes, pods, usageByNode, options),
    // Unschedulable pods are reported as failures instead of sitting in the
    // queue forever.
    pendingQueue: pending.filter((pod) => !unschedulableIds.has(podId(pod))).map(mapPodToTask),
    failedTasks,
  };
}
