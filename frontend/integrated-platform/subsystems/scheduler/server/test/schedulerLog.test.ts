import assert from 'node:assert/strict';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { SchedulerLogWatcher, type FinalScoreDecision } from '../src/schedulerLog.js';

const scoreLine = '"Plugin scored node for pod" pod="scheduler-demo/demo-a" plugin="HybridScore" node="jetson-03" score=85';
const poll = (watcher: SchedulerLogWatcher): Promise<void> => Reflect.get(watcher, 'poll').call(watcher);

test('a stalled log read times out, releases polling and accepts scores on retry', async () => {
  let reads = 0;
  let stalledSignal: AbortSignal | undefined;
  let finishStalled: ((text: string) => void) | undefined;
  const decisions: FinalScoreDecision[] = [];
  const watcher = new SchedulerLogWatcher({
    findPod: async () => 'scheduler-a',
    readLog: async (_pod, _since, signal) => {
      reads += 1;
      if (reads === 1) {
        stalledSignal = signal;
        return new Promise<string>((resolve) => { finishStalled = resolve; });
      }
      return scoreLine;
    },
  }, (decision) => decisions.push(decision), 30);

  const stalled = poll(watcher);
  await delay(1);
  await poll(watcher);
  assert.equal(reads, 1, 'polls do not overlap');
  await stalled;
  assert.equal(stalledSignal?.aborted, true);

  await poll(watcher);
  assert.equal(reads, 2, 'collection resumes after the timeout');
  finishStalled?.(scoreLine.replace('demo-a', 'stale-pod'));
  await delay(450);
  await poll(watcher);
  assert.equal(decisions.length, 1);
  assert.equal(decisions[0].podKey, 'scheduler-demo/demo-a');
  assert.equal(decisions[0].nodes[0].total, 85);
  assert.equal(watcher.get('scheduler-demo/stale-pod'), null);
});

test('scheduler discovery is also bounded and can recover', async () => {
  let discoveries = 0;
  let discoverySignal: AbortSignal | undefined;
  const watcher = new SchedulerLogWatcher({
    findPod: async (signal) => {
      discoveries += 1;
      if (discoveries === 1) {
        discoverySignal = signal;
        return new Promise<string | null>(() => {});
      }
      return 'scheduler-a';
    },
    readLog: async () => scoreLine,
  }, () => {}, 30);
  await poll(watcher);
  assert.equal(discoverySignal?.aborted, true);
  await poll(watcher);
  assert.equal(discoveries, 2);
});
