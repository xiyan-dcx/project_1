/**
 * Reads the real scheduler's own scoring output.
 *
 * kube-scheduler prints, at -v=10, one line per plugin per candidate node:
 *
 *   "Plugin scored node for pod" pod="ns/name" plugin="HybridScore" node="jetson-03" score=95
 *
 * `score` is already normalised and multiplied by the plugin weight, so the sum
 * over plugins is exactly the node total the scheduler ranks on. This module
 * turns those lines back into the decision the scheduler actually made, which is
 * what the page displays instead of a mirrored estimate.
 */

export interface PluginScore {
  name: string;
  score: number;
}

export interface FinalNodeScore {
  node: string;
  total: number;
  plugins: PluginScore[];
}

export interface FinalScoreDecision {
  podKey: string;
  nodes: FinalNodeScore[];
  bestScore: number;
  bestNodes: string[];
  /** Node the scheduler actually bound the pod to, filled in by the proxy. */
  chosenNode?: string;
  scoredAt: number;
}

export interface SchedulerLogSource {
  /** Returns the scheduler pod currently worth reading, or null. */
  findPod: (signal?: AbortSignal) => Promise<string | null>;
  /** Returns raw log text for that pod, optionally since an RFC3339 time. */
  readLog: (podName: string, sinceTime?: string, signal?: AbortSignal) => Promise<string>;
}

const SCORE_LINE = /pod="([^"]+)" plugin="([^"]+)" node="([^"]+)" score=(-?\d+)/;
/**
 * The page switches pods faster than this, so the log has to be drained
 * quickly: a slow poll would let the scheduler's score arrive after the panel
 * has already moved on.
 */
const POLL_INTERVAL_MS = 1000;
/** A pod's lines arrive in one burst; wait this long after the last one. */
const PUBLISH_IDLE_MS = 400;
const SEEN_LIMIT = 5000;
const HISTORY_LIMIT = 100;

interface PendingPod {
  nodes: Map<string, Map<string, number>>;
  lastSeenAt: number;
  firstSeenAt: number;
}

export class SchedulerLogWatcher {
  private readonly pending = new Map<string, PendingPod>();
  private readonly history = new Map<string, FinalScoreDecision>();
  private readonly seen = new Set<string>();
  private podName: string | null = null;
  private lastPolledAt: Date | null = null;
  private timer: ReturnType<typeof setInterval> | null = null;
  private polling = false;
  private lastErrorLoggedAt = 0;

  constructor(
    private readonly source: SchedulerLogSource,
    private readonly onDecision: (decision: FinalScoreDecision) => void,
    private readonly requestTimeoutMs = 8000,
  ) {}

  start() {
    if (this.timer) return;
    this.timer = setInterval(() => {
      void this.poll();
    }, POLL_INTERVAL_MS);
    void this.poll();
  }

  stop() {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }

  /** Most recent decision for a pod, if its scores have already been parsed. */
  get(podKey: string) {
    return this.history.get(podKey) ?? null;
  }

  recent(limit = 30) {
    return [...this.history.values()].slice(-limit);
  }

  private rememberLine(key: string) {
    if (this.seen.has(key)) return false;

    this.seen.add(key);
    if (this.seen.size > SEEN_LIMIT) {
      const oldest = this.seen.values().next().value;
      if (oldest !== undefined) this.seen.delete(oldest);
    }

    return true;
  }

  private async poll() {
    if (this.polling) return;
    this.polling = true;
    const controller = new AbortController();
    let timeout: ReturnType<typeof setTimeout> | undefined;

    try {
      // A disconnected API request must not hold the polling lock forever.
      // Pass cancellation through to the client and also bound the promise in
      // case a source does not honour the signal.
      const result = await Promise.race([
        (async () => {
          const podName = await this.source.findPod(controller.signal);
          if (!podName) return null;
          const sinceTime = podName === this.podName && this.lastPolledAt
            ? new Date(this.lastPolledAt.getTime() - 1500).toISOString()
            : undefined;
          const text = await this.source.readLog(podName, sinceTime, controller.signal);
          return { podName, text };
        })(),
        new Promise<never>((_resolve, reject) => {
          timeout = setTimeout(() => {
            reject(new Error(`scheduler log request timed out after ${this.requestTimeoutMs}ms`));
            controller.abort();
          }, this.requestTimeoutMs);
        }),
      ]);

      if (!result) return;
      const { podName, text } = result;

      if (podName !== this.podName) {
        // A rollout replaced the pod; its log starts from scratch.
        this.podName = podName;
        this.lastPolledAt = null;
        this.seen.clear();
      }

      this.lastPolledAt = new Date();
      this.consume(text);
    } catch (error) {
      // Retry on the next tick, but leave evidence when collection fails.
      if (Date.now() - this.lastErrorLoggedAt >= 60000) {
        this.lastErrorLoggedAt = Date.now();
        console.warn('[scheduler-log] collection failed; retrying:', error instanceof Error ? error.message : String(error));
      }
    } finally {
      if (timeout) clearTimeout(timeout);
      this.polling = false;
      this.publishIdle();
    }
  }

  private consume(text: string) {
    const now = Date.now();

    for (const line of text.split('\n')) {
      const match = SCORE_LINE.exec(line);
      if (!match) continue;
      if (!this.rememberLine(line.trim())) continue;

      const [, podKey, plugin, node, rawScore] = match;
      const entry = this.pending.get(podKey) ?? {
        nodes: new Map<string, Map<string, number>>(),
        firstSeenAt: now,
        lastSeenAt: now,
      };
      const plugins = entry.nodes.get(node) ?? new Map<string, number>();

      plugins.set(plugin, Number(rawScore));
      entry.nodes.set(node, plugins);
      entry.lastSeenAt = now;
      this.pending.set(podKey, entry);
    }
  }

  private publishIdle() {
    const now = Date.now();

    for (const [podKey, entry] of this.pending) {
      if (now - entry.lastSeenAt < PUBLISH_IDLE_MS) continue;

      this.pending.delete(podKey);

      const nodes: FinalNodeScore[] = [...entry.nodes.entries()]
        .map(([node, plugins]) => {
          const scored = [...plugins.entries()].map(([name, score]) => ({ name, score }));
          return { node, total: scored.reduce((sum, item) => sum + item.score, 0), plugins: scored };
        })
        .sort((left, right) => right.total - left.total);

      if (nodes.length === 0) continue;

      const bestScore = nodes[0].total;
      const decision: FinalScoreDecision = {
        podKey,
        nodes,
        bestScore,
        bestNodes: nodes.filter((node) => node.total === bestScore).map((node) => node.node),
        scoredAt: entry.firstSeenAt,
      };

      this.history.set(podKey, decision);
      while (this.history.size > HISTORY_LIMIT) {
        const oldest = this.history.keys().next().value;
        if (oldest === undefined) break;
        this.history.delete(oldest);
      }

      this.onDecision(decision);
    }
  }
}
