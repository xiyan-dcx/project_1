import type { FinalScoreDecision } from './schedulerLog.js';

export type SchedulerStrategy = 'ClassicScheduler' | 'LLMScheduler';
export type Priority = 'low' | 'normal' | 'high';
export type LogTone = 'info' | 'success' | 'warning' | 'error' | 'muted';

export interface Task {
  id: string;
  name: string;
  reqCpu: number;
  reqMem: number;
  createdAt: number;
  image: string;
  priority: Priority;
}

export interface ScheduledPod extends Task {
  boundAt: number;
  /** True when this demo created the pod, i.e. it is safe to delete here. */
  managed?: boolean;
}

export interface ClusterNode {
  id: string;
  name: string;
  zone: string;
  role: string;
  capacityCpu: number;
  capacityMem: number;
  observedCpu?: number;
  observedMem?: number;
  observedAt?: number;
  metricsSource?: 'metrics-server';
  usedCpu: number;
  usedMem: number;
  podCount?: number;
  pods: ScheduledPod[];
}

export interface FailedTask extends Task {
  failedAt: number;
  reason: string;
}

export interface K8sSnapshot {
  nodes: ClusterNode[];
  pendingQueue: Task[];
  failedTasks: FailedTask[];
}

export interface SchedulerDecision {
  targetNodeId: string | null;
  score?: number;
  reason?: string;
}

export interface HybridScoreComponent {
  name: string;
  weight: number;
  value: number;
  contribution: number;
}

export interface HybridScoreBreakdown {
  total: number;
  components: HybridScoreComponent[];
}

/** Payload describing one binding performed by the external scheduler. */
export interface ScheduledPayload {
  id: string;
  task: Task;
  nodeName: string;
  scheduledAt: number;
  latencyMs: number;
  profile: string;
  intentSha256: string;
  score: HybridScoreBreakdown;
}

export interface StreamEvent {
  type: 'snapshot' | 'task' | 'nodeUpdate' | 'failed' | 'log' | 'scheduled' | 'finalScore';
  nodes?: ClusterNode[];
  pendingQueue?: Task[];
  failedTasks?: FailedTask[];
  task?: Task;
  reason?: string;
  message?: string;
  tone?: LogTone;
  /** Populated for `scheduled`: a pod the external scheduler just bound. */
  nodeName?: string;
  scheduledAt?: number;
  latencyMs?: number;
  profile?: string;
  intentSha256?: string;
  score?: HybridScoreBreakdown;
  /**
   * Recent bindings, attached to every snapshot so a client that missed an SSE
   * message (or joined late) can reconcile instead of silently losing them.
   */
  recentScheduled?: ScheduledPayload[];
  /** The scheduler's own weighted node scores, parsed from its verbose log. */
  finalScore?: FinalScoreDecision;
  recentFinalScores?: FinalScoreDecision[];
  /** Cluster clock at the moment the snapshot was produced, for skew correction. */
  serverNow?: number;
}
