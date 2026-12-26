import { createHash } from 'node:crypto';
import type { V1Node, V1Pod } from '@kubernetes/client-node';
import yaml from 'js-yaml';
import { parseCpu, parseMemoryGiB } from './quantity.js';

/**
 * Mirror of the in-process HybridScore plugin of the real scheduler
 * (hybridscheduler_based_llm/pkg/plugin/hybridscore.go and pkg/intent/intent.go).
 *
 * The scheduler does not expose per-pod scores, so this module re-implements the
 * same formula over the same inputs (intent ConfigMap weights, pod requests,
 * node snapshot) in order to explain what the algorithm computed for the node
 * the real scheduler actually picked.
 */

export const INTENT_COMPONENTS = [
  'spreading',
  'packing',
  'cpu_remaining',
  'memory_remaining',
  'memory_balance',
  'cpu_memory_balance',
  'topology_spread',
  'scarce_resource_protection',
] as const;

export type IntentComponent = (typeof INTENT_COMPONENTS)[number];

export interface IntentProfile {
  weights: Record<string, number>;
}

export interface IntentDocument {
  apiVersion?: string;
  kind?: string;
  fallbackProfile: string;
  profiles: Record<string, IntentProfile>;
  hash: string;
}

export class IntentParseError extends Error {}

export function parseIntent(raw: string): IntentDocument {
  let parsed: unknown;

  try {
    parsed = yaml.load(raw);
  } catch (error) {
    throw new IntentParseError(error instanceof Error ? error.message : 'invalid YAML');
  }

  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new IntentParseError('intent must be a single YAML document mapping');
  }

  const source = parsed as Record<string, unknown>;
  const rawProfiles = source.profiles;

  if (!rawProfiles || typeof rawProfiles !== 'object' || Array.isArray(rawProfiles)) {
    throw new IntentParseError('intent is missing profiles');
  }

  const fallbackProfile = typeof source.fallbackProfile === 'string' && source.fallbackProfile ? source.fallbackProfile : 'balanced';
  const profiles: Record<string, IntentProfile> = {};

  for (const [name, value] of Object.entries(rawProfiles as Record<string, unknown>)) {
    if (!name || !value || typeof value !== 'object' || Array.isArray(value)) {
      throw new IntentParseError(`empty profile or weights: ${name}`);
    }

    const rawWeights = (value as Record<string, unknown>).weights;

    if (!rawWeights || typeof rawWeights !== 'object' || Array.isArray(rawWeights)) {
      throw new IntentParseError(`empty profile or weights: ${name}`);
    }

    const weights: Record<string, number> = {};

    for (const [component, amount] of Object.entries(rawWeights as Record<string, unknown>)) {
      const value = typeof amount === 'number' ? amount : Number(amount);
      const known = (INTENT_COMPONENTS as readonly string[]).includes(component);

      if (!known || !Number.isFinite(value) || value <= 0) {
        throw new IntentParseError(`invalid weight ${name}/${component}`);
      }

      weights[component] = value;
    }

    if (Object.keys(weights).length === 0) {
      throw new IntentParseError(`empty profile or weights: ${name}`);
    }

    profiles[name] = { weights };
  }

  if (!profiles[fallbackProfile]) {
    throw new IntentParseError(`missing fallback profile "${fallbackProfile}"`);
  }

  return {
    apiVersion: typeof source.apiVersion === 'string' ? source.apiVersion : undefined,
    kind: typeof source.kind === 'string' ? source.kind : undefined,
    fallbackProfile,
    profiles,
    hash: createHash('sha256').update(raw, 'utf8').digest('hex'),
  };
}

export function weightsForProfile(doc: IntentDocument, profile: string): Record<string, number> {
  const selected = doc.profiles[profile] ?? doc.profiles[doc.fallbackProfile];
  return { ...selected.weights };
}

/** Mirrors resourcehelper.PodRequests: max(sum(containers), max(initContainers)) + overhead. */
export function podRequest(pod: V1Pod): { cpu: number; mem: number } {
  let containerCpu = 0;
  let containerMem = 0;
  let initCpu = 0;
  let initMem = 0;

  for (const container of pod.spec?.containers ?? []) {
    containerCpu += parseCpu(container.resources?.requests?.cpu);
    containerMem += parseMemoryGiB(container.resources?.requests?.memory);
  }

  for (const container of pod.spec?.initContainers ?? []) {
    initCpu = Math.max(initCpu, parseCpu(container.resources?.requests?.cpu));
    initMem = Math.max(initMem, parseMemoryGiB(container.resources?.requests?.memory));
  }

  return {
    cpu: Math.max(containerCpu, initCpu) + parseCpu(pod.spec?.overhead?.cpu),
    mem: Math.max(containerMem, initMem) + parseMemoryGiB(pod.spec?.overhead?.memory),
  };
}

export function profileForPod(pod: V1Pod): string {
  const labels = pod.metadata?.labels ?? {};
  const explicit = labels['hybrid-scheduler.io/profile'] || labels['workload-type'];

  if (explicit) return explicit;

  const { cpu, mem } = podRequest(pod);

  if (cpu >= 4 && mem >= 16) return 'resource-hungry';
  if (cpu >= 2 && cpu >= mem / 2) return 'cpu-intensive';
  if (mem >= 4 && mem >= cpu * 4) return 'memory-intensive';
  return 'balanced';
}

export function nodeTopology(node: V1Node): { zone: string; hostname: string } {
  const labels = node.metadata?.labels ?? {};
  const zone = labels['topology.kubernetes.io/zone'] || labels['failure-domain.beta.kubernetes.io/zone'] || '';
  return { zone, hostname: labels['kubernetes.io/hostname'] ?? '' };
}

function ratio(used: number, total: number): number {
  if (total <= 0) return 1;
  return Math.max(0, Math.min(1, used / total));
}

/** Go's math.RoundToEven, which the plugin uses for every component. */
function roundToEven(value: number): number {
  const floor = Math.floor(value);
  const diff = value - floor;

  if (diff > 0.5) return floor + 1;
  if (diff < 0.5) return floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

function rounded(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(100, roundToEven(value)));
}

export interface MirrorPod {
  profile: string;
  terminal: boolean;
}

export interface MirrorNode {
  id: string;
  name: string;
  zone: string;
  hostname: string;
  labels: Record<string, string>;
  allocatableCpu: number;
  allocatableMem: number;
  requestedCpu: number;
  requestedMem: number;
  pods: MirrorPod[];
}

export interface PodScoringInput {
  reqCpu: number;
  reqMem: number;
  profile: string;
}

/** Builds the scorer input for a pod, keeping request units aligned with the plugin. */
export function scoringInput(pod: V1Pod): PodScoringInput {
  const request = podRequest(pod);
  return { reqCpu: request.cpu, reqMem: request.mem, profile: profileForPod(pod) };
}

export interface ComponentScore {
  name: IntentComponent;
  weight: number;
  value: number;
  contribution: number;
}

export interface ScoreBreakdown {
  nodeId: string;
  total: number;
  components: ComponentScore[];
}

function isTerminal(pod: V1Pod) {
  return pod.status?.phase === 'Succeeded' || pod.status?.phase === 'Failed';
}

/** Builds the mirror view of the scheduler's NodeInfo snapshot. */
export function buildMirrorNodes(nodes: V1Node[], pods: V1Pod[]): MirrorNode[] {
  const byNode = new Map<string, V1Pod[]>();

  for (const pod of pods) {
    const nodeName = pod.spec?.nodeName;
    if (!nodeName) continue;
    const current = byNode.get(nodeName) ?? [];
    current.push(pod);
    byNode.set(nodeName, current);
  }

  return nodes.map((node) => {
    const name = node.metadata?.name ?? 'unknown-node';
    const assigned = byNode.get(name) ?? [];
    const { zone, hostname } = nodeTopology(node);

    let requestedCpu = 0;
    let requestedMem = 0;

    for (const pod of assigned) {
      const request = podRequest(pod);
      requestedCpu += request.cpu;
      requestedMem += request.mem;
    }

    return {
      id: name,
      name,
      zone,
      hostname,
      labels: node.metadata?.labels ?? {},
      allocatableCpu: parseCpu(node.status?.allocatable?.cpu ?? node.status?.capacity?.cpu),
      allocatableMem: parseMemoryGiB(node.status?.allocatable?.memory ?? node.status?.capacity?.memory),
      requestedCpu,
      requestedMem,
      pods: assigned.map((pod) => ({ profile: profileForPod(pod), terminal: isTerminal(pod) })),
    };
  });
}

export function canFit(pod: PodScoringInput, node: MirrorNode) {
  return (
    node.requestedCpu + pod.reqCpu <= node.allocatableCpu && node.requestedMem + pod.reqMem <= node.allocatableMem
  );
}

/**
 * Mirrors plugin.prepare(): one immutable intent snapshot per cycle plus the
 * same-profile pod counts per zone and per host across candidate nodes.
 */
function prepareCounts(pod: PodScoringInput, candidates: MirrorNode[]) {
  const zones = new Map<string, number>();
  const hosts = new Map<string, number>();

  for (const node of candidates) {
    for (const resident of node.pods) {
      if (resident.terminal || resident.profile !== pod.profile) continue;
      if (node.zone) zones.set(node.zone, (zones.get(node.zone) ?? 0) + 1);
      if (node.hostname) hosts.set(node.hostname, (hosts.get(node.hostname) ?? 0) + 1);
    }
  }

  return { zones, hosts };
}

function componentValue(
  component: IntentComponent,
  node: MirrorNode,
  pod: PodScoringInput,
  counts: { zones: Map<string, number>; hosts: Map<string, number> },
): number {
  const cpu = ratio(node.requestedCpu + pod.reqCpu, node.allocatableCpu);
  const mem = ratio(node.requestedMem + pod.reqMem, node.allocatableMem);

  switch (component) {
    case 'spreading':
      return (1 - (cpu + mem) / 2) * 100;
    case 'packing':
      return ((cpu + mem) / 2) * 100;
    case 'cpu_remaining':
      return (1 - cpu) * 100;
    case 'memory_remaining':
    case 'memory_balance':
      return (1 - mem) * 100;
    case 'cpu_memory_balance':
      return (1 - Math.abs(cpu - mem)) * 100;
    case 'topology_spread': {
      const zoneCount = counts.zones.get(node.zone) ?? 0;
      const hostCount = counts.hosts.get(node.hostname) ?? 0;
      return 100 - (zoneCount * 15 + hostCount * 25);
    }
    case 'scarce_resource_protection': {
      let value = 100;

      if (node.labels['cpu-tier'] === 'premium') {
        value -= pod.profile === 'cpu-intensive' || pod.profile === 'resource-hungry' ? 10 : 60;
      }

      if (node.labels['memory-tier'] === 'high') {
        value -= pod.profile === 'memory-intensive' || pod.profile === 'resource-hungry' ? 10 : 50;
      }

      return value;
    }
    default:
      return 0;
  }
}

export function scoreNode(
  node: MirrorNode,
  pod: PodScoringInput,
  weights: Record<string, number>,
  counts: { zones: Map<string, number>; hosts: Map<string, number> },
): ScoreBreakdown {
  const components: ComponentScore[] = [];
  let sum = 0;
  let total = 0;

  for (const component of INTENT_COMPONENTS) {
    const weight = weights[component] ?? 0;
    if (weight === 0) continue;

    const value = rounded(componentValue(component, node, pod, counts));
    sum += value * weight;
    total += weight;
    components.push({ name: component, weight, value, contribution: value * weight });
  }

  return {
    nodeId: node.id,
    total: total <= 0 ? 0 : rounded(sum / total),
    components,
  };
}

export function scoreCandidates(
  pod: PodScoringInput,
  candidates: MirrorNode[],
  doc: IntentDocument,
): ScoreBreakdown[] {
  const weights = weightsForProfile(doc, pod.profile);
  const counts = prepareCounts(pod, candidates);

  return candidates.map((node) => scoreNode(node, pod, weights, counts));
}

export function scorePodOnNode(
  pod: PodScoringInput,
  nodeId: string,
  nodes: MirrorNode[],
  doc: IntentDocument,
): ScoreBreakdown {
  const candidates = nodes.filter((node) => canFit(pod, node));
  const pool = candidates.some((node) => node.id === nodeId) ? candidates : nodes;
  const breakdowns = scoreCandidates(pod, pool, doc);
  const hit = breakdowns.find((item) => item.nodeId === nodeId);

  return hit ?? { nodeId, total: 0, components: [] };
}
