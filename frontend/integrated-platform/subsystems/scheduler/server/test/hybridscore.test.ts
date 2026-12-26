import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import type { V1Node, V1Pod } from '@kubernetes/client-node';
import {
  buildMirrorNodes,
  IntentParseError,
  parseIntent,
  podRequest,
  profileForPod,
  scoringInput,
  scoreCandidates,
  type IntentDocument,
} from '../src/hybridscore.js';

function makePod(cpu: string, memory: string, nodeName?: string): V1Pod {
  return {
    metadata: { name: `pod-${cpu}-${memory}`, namespace: 'scheduler-demo' },
    spec: {
      nodeName,
      containers: [{ name: 'workload', resources: { requests: { cpu, memory } } }],
    },
  } as unknown as V1Pod;
}

function makeNode(name: string, labels: Record<string, string> = {}): V1Node {
  return {
    metadata: { name, labels },
    status: { allocatable: { cpu: '8', memory: '16Gi' } },
  } as unknown as V1Node;
}

function doc(component: string): IntentDocument {
  return parseIntent(`profiles:\n  balanced:\n    weights:\n      ${component}: 100\n`);
}

// Fixture copied from pkg/plugin/hybridscore_test.go TestComponents.
function componentFixture() {
  const resident = makePod('1', '2Gi', 'a');
  const node = makeNode('a', {
    'kubernetes.io/hostname': 'a',
    'topology.kubernetes.io/zone': 'z',
    'cpu-tier': 'premium',
    'memory-tier': 'high',
  });
  return { nodes: buildMirrorNodes([node], [resident]), pod: scoringInput(makePod('1', '2Gi')) };
}

test('each scoring component matches the Go plugin expectations', () => {
  const { nodes, pod } = componentFixture();
  const expected: Record<string, number> = {
    spreading: 75,
    packing: 25,
    cpu_remaining: 75,
    memory_remaining: 75,
    memory_balance: 75,
    cpu_memory_balance: 100,
    topology_spread: 60,
    scarce_resource_protection: 0,
  };

  for (const [component, want] of Object.entries(expected)) {
    const [breakdown] = scoreCandidates(pod, nodes, doc(component));
    assert.equal(breakdown.total, want, `${component} expected ${want} got ${breakdown.total}`);
  }
});

test('topology_spread ignores pods that already reached a terminal phase', () => {
  const finished = makePod('2', '1Gi', 'a');
  finished.status = { phase: 'Succeeded' } as V1Pod['status'];
  const nodes = buildMirrorNodes([makeNode('a', { 'kubernetes.io/hostname': 'a' })], [finished]);

  const [breakdown] = scoreCandidates(scoringInput(makePod('2', '1Gi')), nodes, doc('topology_spread'));

  assert.equal(breakdown.total, 100);
});

test('scarce_resource_protection only discounts a premium tier for compatible profiles', () => {
  const nodes = buildMirrorNodes([makeNode('a', { 'cpu-tier': 'premium' })], []);
  const cpuPod = scoringInput(makePod('2', '1Gi'));

  assert.equal(cpuPod.profile, 'cpu-intensive');
  assert.equal(scoreCandidates(cpuPod, nodes, doc('scarce_resource_protection'))[0].total, 90);

  const balancedPod = scoringInput(makePod('1', '2Gi'));
  const both = buildMirrorNodes(
    [makeNode('a', { 'cpu-tier': 'premium', 'memory-tier': 'high' })],
    [],
  );

  assert.equal(balancedPod.profile, 'balanced');
  assert.equal(scoreCandidates(balancedPod, both, doc('scarce_resource_protection'))[0].total, 0);
});

test('podRequest accounts for init containers and overhead like PodRequests', () => {
  const pod = makePod('500m', '1Gi');
  pod.spec!.initContainers = [
    { name: 'init', resources: { requests: { cpu: '2', memory: '4Gi' } } },
  ];
  pod.spec!.overhead = { cpu: '100m' };

  assert.deepEqual(podRequest(pod), { cpu: 2.1, mem: 4 });
});

test('profile inference follows request thresholds and label precedence', () => {
  assert.equal(profileForPod(makePod('2500m', '1Gi')), 'cpu-intensive');
  assert.equal(profileForPod(makePod('500m', '8Gi')), 'memory-intensive');
  assert.equal(profileForPod(makePod('8', '32Gi')), 'resource-hungry');
  assert.equal(profileForPod(makePod('500m', '1Gi')), 'balanced');

  const labelled = makePod('500m', '1Gi');
  labelled.metadata!.labels = { 'hybrid-scheduler.io/profile': 'custom', 'workload-type': 'other' };
  assert.equal(profileForPod(labelled), 'custom');

  const workloadTypeOnly = makePod('500m', '1Gi');
  workloadTypeOnly.metadata!.labels = { 'workload-type': 'other' };
  assert.equal(profileForPod(workloadTypeOnly), 'other');
});

test('weighted totals normalise by the profile weight sum', () => {
  const { nodes, pod } = componentFixture();
  const intent = parseIntent(
    ['profiles:', '  balanced:', '    weights:', '      cpu_remaining: 55', '      spreading: 15', '      topology_spread: 20', '      scarce_resource_protection: 10', ''].join(
      '\n',
    ),
  );

  const [breakdown] = scoreCandidates(pod, nodes, intent);

  // 75*55 + 75*15 + 60*20 + 0*10 = 6450; 6450 / 100 = 64.5
  // The plugin rounds with math.RoundToEven, so 64.5 collapses to 64 (not 65 like Math.round).
  assert.equal(breakdown.total, 64);
  assert.deepEqual(
    breakdown.components.map((component) => [component.name, component.value, component.weight, component.contribution]),
    [
      ['spreading', 75, 15, 1125],
      ['cpu_remaining', 75, 55, 4125],
      ['topology_spread', 60, 20, 1200],
      ['scarce_resource_protection', 0, 10, 0],
    ],
  );
});

test('zero weight components are skipped from the breakdown', () => {
  const { nodes, pod } = componentFixture();
  const intent = parseIntent(
    ['profiles:', '  balanced:', '    weights:', '      spreading: 40', '      cpu_memory_balance: 30', '      topology_spread: 20', '      scarce_resource_protection: 10', ''].join(
      '\n',
    ),
  );

  const [breakdown] = scoreCandidates(pod, nodes, intent);

  assert.deepEqual(
    breakdown.components.map((component) => component.name),
    ['spreading', 'cpu_memory_balance', 'topology_spread', 'scarce_resource_protection'],
  );
});

test('intent parsing rejects invalid documents and keeps the content hash', () => {
  const raw = 'profiles:\n  balanced:\n    weights:\n      spreading: 100\n';
  const parsed = parseIntent(raw);

  assert.equal(parsed.hash, createHash('sha256').update(raw, 'utf8').digest('hex'));
  assert.equal(parsed.fallbackProfile, 'balanced');

  assert.throws(() => parseIntent('invalid'), IntentParseError);
  assert.throws(() => parseIntent('profiles:\n  other:\n    weights:\n      spreading: 1\n'), IntentParseError);
  assert.throws(() => parseIntent('profiles:\n  balanced:\n    weights:\n      unknown_component: 1\n'), IntentParseError);
  assert.throws(() => parseIntent('profiles:\n  balanced:\n    weights:\n      spreading: -1\n'), IntentParseError);
  assert.throws(() => parseIntent('profiles:\n  balanced:\n    weights: {}\n'), IntentParseError);
});
