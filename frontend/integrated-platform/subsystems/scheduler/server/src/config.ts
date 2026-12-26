export const config = {
  port: Number(process.env.PORT ?? 8080),
  namespace: process.env.K8S_NAMESPACE ?? 'scheduler-demo',
  schedulerName: process.env.K8S_SCHEDULER_NAME ?? 'demo-scheduler',
  // 'external' means a real scheduler owns the binding: the proxy only observes.
  schedulerOwner: process.env.K8S_SCHEDULER_OWNER ?? 'proxy',
  intentNamespace: process.env.K8S_INTENT_NAMESPACE ?? 'kube-system',
  intentName: process.env.K8S_INTENT_NAME ?? 'hybridscheduler-intent',
  /**
   * Node the demo pods must avoid. Leave empty to let the scheduler place them
   * anywhere a normal tolerant workload could go, including the control plane.
   */
  demoExcludeNode: process.env.DEMO_EXCLUDE_NODE ?? '',
  /**
   * Demo pods carry a catch-all NoSchedule toleration, the same shape DaemonSets
   * use, so the real scheduler may place them on any node, including ones
   * tainted as reserved (the control plane, the metrics node). NoExecute taints
   * are left untouched. Turn off to make the demo pods respect reservations
   * again.
   */
  demoTolerateNoScheduleTaints: (process.env.DEMO_TOLERATE_NO_SCHEDULE_TAINTS ?? 'true') !== 'false',
  testPodImage: process.env.TEST_POD_IMAGE ?? 'docker.io/jolyonjian/apps:cpu-1.0',
  // Demo pods are created behind a scheduling gate so they genuinely queue up
  // and are released one at a time onto the real scheduler.
  demoGateName: process.env.DEMO_GATE_NAME ?? 'scheduler-demo/pending',
  /**
   * Gap between letting queued demo pods out of their scheduling gate. Wide
   * enough that each pod's scoring and binding stays watchable on the page.
   */
  demoReleaseIntervalMs: Number(process.env.DEMO_RELEASE_INTERVAL_MS ?? 2000),
  /**
   * Optional: how many pods per burst request more than the cluster can offer,
   * so the real scheduler marks them Unschedulable. Off by default - set
   * DEMO_UNSCHEDULABLE_PER_BURST=1 (or more) only when demonstrating the
   * failure path.
   */
  demoUnschedulablePerBurst: Number(process.env.DEMO_UNSCHEDULABLE_PER_BURST ?? 0),
  /**
   * How long a finished demo pod stays visible before the proxy deletes it.
   * Every demo pod carries activeDeadlineSeconds and runs a loop that never
   * exits, so it always ends by being killed, and this clears it off the nodes
   * right after that. Set to a negative number to keep finished pods until they
   * are removed by hand.
   */
  demoPodTerminalGraceSeconds: Number(process.env.DEMO_POD_TERMINAL_GRACE_SECONDS ?? 10),
  testPodCountLimit: Number(process.env.TEST_POD_COUNT_LIMIT ?? 50),
  metricsPollIntervalMs: Number(process.env.METRICS_POLL_INTERVAL_MS ?? 3000),
  prometheusNamespace: process.env.PROMETHEUS_NAMESPACE ?? 'monitoring',
  prometheusService: process.env.PROMETHEUS_SERVICE ?? 'prometheus-k8s',
  prometheusPort: Number(process.env.PROMETHEUS_PORT ?? 9090),
  prometheusTimeoutMs: Number(process.env.PROMETHEUS_TIMEOUT_MS ?? 8000),
  monitorCacheTtlMs: Number(process.env.MONITOR_CACHE_TTL_MS ?? 3000),
};
