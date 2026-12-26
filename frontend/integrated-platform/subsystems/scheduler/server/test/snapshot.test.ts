import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { V1Node, V1Pod } from '@kubernetes/client-node';
import {
  buildSnapshot,
  isPendingForScheduler,
  mapPodToTask,
  nodeContentSignature,
  terminalTimestamp,
} from '../src/snapshot.js';

const schedulerName = 'demo-scheduler';

function pod(overrides: Partial<V1Pod>): V1Pod {
  return {
    metadata: {
      namespace: 'scheduler-demo',
      name: 'pod-a',
      creationTimestamp: new Date('2026-06-08T00:00:00Z'),
    },
    spec: {
      schedulerName,
      containers: [
        {
          name: 'main',
          image: 'nginx',
          resources: {
            requests: {
              cpu: '500m',
              memory: '512Mi',
            },
          },
        },
      ],
    },
    status: {
      phase: 'Pending',
    },
    ...overrides,
  };
}

test('mapPodToTask maps resource requests and identity', () => {
  const task = mapPodToTask(pod({}));

  assert.equal(task.id, 'scheduler-demo/pod-a');
  assert.equal(task.reqCpu, 0.5);
  assert.equal(task.reqMem, 0.5);
  assert.equal(task.image, 'nginx');
});

test('isPendingForScheduler only accepts unbound pods for configured scheduler', () => {
  assert.equal(isPendingForScheduler(pod({}), schedulerName), true);
  assert.equal(isPendingForScheduler(pod({ spec: { schedulerName, nodeName: 'node-a', containers: [] } }), schedulerName), false);
  assert.equal(isPendingForScheduler(pod({ spec: { schedulerName: 'default-scheduler', containers: [] } }), schedulerName), false);
});

test('buildSnapshot separates pending and bound pods', () => {
  const node: V1Node = {
    metadata: {
      name: 'node-a',
      labels: {
        'topology.kubernetes.io/zone': 'az-a',
      },
    },
    status: {
      allocatable: {
        cpu: '4',
        memory: '8Gi',
      },
    },
  };
  const pending = pod({});
  const bound = pod({
    metadata: { namespace: 'scheduler-demo', name: 'pod-b' },
    spec: { schedulerName, nodeName: 'node-a', containers: pending.spec?.containers ?? [] },
    status: { phase: 'Running', startTime: new Date('2026-06-08T00:01:00Z') },
  });
  const snapshot = buildSnapshot([node], [pending, bound], schedulerName);

  assert.equal(snapshot.pendingQueue.length, 1);
  assert.equal(snapshot.nodes[0].pods.length, 1);
  assert.equal(snapshot.nodes[0].usedCpu, 0.5);
  assert.equal(snapshot.nodes[0].usedMem, 0.5);
});

test('buildSnapshot keeps request usage separate from live observed metrics', () => {
  const node: V1Node = {
    metadata: {
      name: 'node-a',
    },
    status: {
      allocatable: {
        cpu: '4',
        memory: '8Gi',
      },
    },
  };
  const bound = pod({
    spec: { schedulerName, nodeName: 'node-a', containers: pod({}).spec?.containers ?? [] },
    status: { phase: 'Running' },
  });
  const snapshot = buildSnapshot(
    [node],
    [bound],
    schedulerName,
    new Map([['node-a', { cpu: 0.12, mem: 1.25, observedAt: new Date('2026-06-10T00:00:00Z').getTime() }]]),
  );

  assert.equal(snapshot.nodes[0].usedCpu, 0.5);
  assert.equal(snapshot.nodes[0].usedMem, 0.5);
  assert.equal(snapshot.nodes[0].observedCpu, 0.12);
  assert.equal(snapshot.nodes[0].observedMem, 1.25);
  assert.equal(snapshot.nodes[0].metricsSource, 'metrics-server');
});

test('buildSnapshot can limit visible pods while keeping total resource accounting', () => {
  const node: V1Node = {
    metadata: {
      name: 'node-a',
    },
    status: {
      allocatable: {
        cpu: '4',
        memory: '8Gi',
      },
    },
  };
  const pods = Array.from({ length: 3 }, (_, index) =>
    pod({
      metadata: { namespace: 'scheduler-demo', name: `pod-${index}` },
      spec: { schedulerName, nodeName: 'node-a', containers: pod({}).spec?.containers ?? [] },
      status: { phase: 'Running' },
    }),
  );
  const snapshot = buildSnapshot([node], pods, schedulerName, new Map(), { podLimitPerNode: 1 });

  assert.equal(snapshot.nodes[0].podCount, 3);
  assert.equal(snapshot.nodes[0].pods.length, 1);
  assert.equal(snapshot.nodes[0].usedCpu, 1.5);
  assert.equal(snapshot.nodes[0].usedMem, 1.5);
});

test('terminalTimestamp reads the last container that stopped', () => {
  const stopped = pod({
    status: {
      phase: 'Failed',
      startTime: new Date('2026-06-08T00:00:00Z'),
      containerStatuses: [
        {
          name: 'load',
          ready: false,
          restartCount: 0,
          image: 'nginx',
          imageID: '',
          state: { terminated: { exitCode: 137, finishedAt: new Date('2026-06-08T00:10:00Z') } },
        },
      ],
    },
  });

  assert.equal(terminalTimestamp(stopped), new Date('2026-06-08T00:10:00Z').getTime());
});

test('terminalTimestamp stays null while the pod is running', () => {
  const running = pod({
    status: {
      phase: 'Running',
      startTime: new Date('2026-06-08T00:00:00Z'),
      containerStatuses: [
        {
          name: 'load',
          ready: true,
          restartCount: 0,
          image: 'nginx',
          imageID: '',
          state: { running: { startedAt: new Date('2026-06-08T00:00:01Z') } },
        },
      ],
    },
  });

  assert.equal(terminalTimestamp(running), null);
});

test('terminalTimestamp falls back to the start time when no container reported stopping', () => {
  const failed = pod({
    metadata: { namespace: 'scheduler-demo', name: 'pod-a', creationTimestamp: new Date('2026-06-08T00:00:00Z') },
    status: { phase: 'Failed', startTime: new Date('2026-06-08T00:00:05Z') },
  });

  assert.equal(terminalTimestamp(failed), new Date('2026-06-08T00:00:05Z').getTime());
});

function node(overrides: Partial<V1Node> = {}): V1Node {
  return {
    metadata: {
      name: 'jetson-03',
      resourceVersion: '100',
      labels: { 'kubernetes.io/hostname': 'jetson-03' },
    },
    status: {
      capacity: { cpu: '8', memory: '16Gi' },
      conditions: [
        { type: 'Ready', status: 'True', lastHeartbeatTime: new Date('2026-06-08T00:00:00Z') },
        { type: 'MemoryPressure', status: 'False', lastHeartbeatTime: new Date('2026-06-08T00:00:00Z') },
      ],
    },
    ...overrides,
  } as V1Node;
}

test('nodeContentSignature ignores the periodic heartbeat report', () => {
  const first = node();
  const second = node({
    metadata: { name: 'jetson-03', resourceVersion: '101', labels: { 'kubernetes.io/hostname': 'jetson-03' } },
    status: {
      capacity: { cpu: '8', memory: '16Gi' },
      conditions: [
        { type: 'Ready', status: 'True', lastHeartbeatTime: new Date('2026-06-08T00:05:00Z') },
        { type: 'MemoryPressure', status: 'False', lastHeartbeatTime: new Date('2026-06-08T00:05:00Z') },
      ],
    },
  });

  assert.equal(nodeContentSignature(first), nodeContentSignature(second));
});

test('nodeContentSignature notices a condition that actually flipped', () => {
  const ready = node();
  const notReady = node({
    status: {
      capacity: { cpu: '8', memory: '16Gi' },
      conditions: [
        { type: 'Ready', status: 'False', lastHeartbeatTime: new Date('2026-06-08T00:05:00Z') },
        { type: 'MemoryPressure', status: 'False', lastHeartbeatTime: new Date('2026-06-08T00:05:00Z') },
      ],
    },
  });

  assert.notEqual(nodeContentSignature(ready), nodeContentSignature(notReady));
});

test('nodeContentSignature notices label and capacity changes', () => {
  const base = node();
  const relabelled = node({
    metadata: { name: 'jetson-03', labels: { 'kubernetes.io/hostname': 'jetson-03', 'topology.kubernetes.io/zone': 'az-a' } },
  });
  const resized = node({
    status: {
      capacity: { cpu: '16', memory: '16Gi' },
      conditions: [{ type: 'Ready', status: 'True', lastHeartbeatTime: new Date('2026-06-08T00:00:00Z') }],
    },
  });

  assert.notEqual(nodeContentSignature(base), nodeContentSignature(relabelled));
  assert.notEqual(nodeContentSignature(base), nodeContentSignature(resized));
});
