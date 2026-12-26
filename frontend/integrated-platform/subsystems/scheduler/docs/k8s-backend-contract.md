# Vue3 展示页的 Kubernetes 后端契约

本文依据 Vue3 页面的 `src/api/k8s.ts`、`src/types/scheduler.ts` 和
`server/src/index.ts`。`hybridscheduler` 负责节点选择和 Pod 绑定，展示代理读取集群
状态和调度器日志，前端展示结果。

## 地址和配置

| 场景 | 页面入口 | 浏览器接口前缀 |
| --- | --- | --- |
| 门户交付 | `/scheduler/` | `/scheduler/api/k8s` |
| p3-2 独立演示 | `http://10.166.33.36:5173/` | `/api/k8s` |

后端实际路由前缀为 `/api/k8s`。门户将 `/scheduler/api/k8s/` 转发到
`http://10.166.33.36:5173/api/k8s/`。
当前构建参数为 `VITE_BASE_PATH` 和 `VITE_ENGINE_API_BASE`；门户构建从
`packages/config/portal_contract.json` 设置两者。旧变量 `VITE_K8S_API_BASE_URL`
已不参与当前实现。没有模拟模式切换，页面连接实际 Kubernetes 集群。

## 页面使用的 REST 接口

以下使用后端路径；从门户访问时将 `/api/k8s` 替换为 `/scheduler/api/k8s`。
POST 使用 `Content-Type: application/json`。

### GET /api/k8s/snapshot?podLimitPerNode=200

返回：

```json
{"nodes": [], "pendingQueue": [], "failedTasks": []}
```

`podLimitPerNode` 限制每个节点返回的 Pod 明细条数，不改变总体资源统计和 `podCount`。
当前页面传入 200。CPU 单位为核，内存为 GiB，时间戳为 Unix 毫秒。

`Task` 字段为 `id`（`namespace/name`）、`name`、`reqCpu`、`reqMem`、`createdAt`、
`image`、`priority`（`low | normal | high`）。`ScheduledPod` 增加 `boundAt` 和
`managed`；`managed: true` 表示可由页面删除的演示 Pod。

`ClusterNode` 字段为 `id`、`name`、`zone`、`role`、`capacityCpu`、`capacityMem`、
`usedCpu`、`usedMem`、`podCount`、`pods`。`capacity*` 使用 Kubernetes allocatable，
`used*` 是绑定 Pod 的资源请求总和。可选字段 `observedCpu`、`observedMem`、
`observedAt`、`metricsSource: "metrics-server"` 表示实时用量。
`FailedTask` 在 `Task` 基础上增加 `failedAt` 和 `reason`。

### POST /api/k8s/tasks/burst

请求：`{"count": 10}`。`count` 是整数，范围为 1 至后端配置上限（默认 50），
省略默认 10。响应：

```json
{"tasks": [], "created": ["scheduler-demo/demo-pod-示例"]}
```

`tasks` 是快照中的本次待调度任务，`created` 是本次创建的全部 Pod 标识。
Pod 带 scheduling gate 进入队列，按 2 秒间隔逐个放行，调度器负责绑定，结果经 SSE
推送。默认运行 10 分钟，到期结束后由代理清理。该接口会真实创建集群演示负载。

### POST /api/k8s/pods/delete

请求：

```json
{"taskId": "scheduler-demo/demo-pod-示例", "confirmed": true}
```

`taskId` 为 `namespace/name`，`confirmed` 必须为 `true`。前端还发送 `nodeId`，
后端不依赖它，删除对象由 `taskId` 确定。只允许删除带
`scheduler-demo/source=k8s-scheduler-api` 标签的演示 Pod，其他对象返回 403。
ServiceAccount 的写权限限制在 `scheduler-demo`。响应为更新后的 `{"nodes": []}`。

## GET /api/k8s/events?initial=false（SSE）

响应类型为 `text/event-stream`。事件采用 JSON，每条后面有空行：

```text
data: {"type":"log","message":"示例日志","tone":"info"}

```

连接成功输出 `: connected` 注释，每 10 秒输出 `: heartbeat`。
`initial=false` 跳过连接时的初始快照，后续快照仍推送。当前页面先读取 REST 快照，
再开启事件流；省略参数时会先发送初始快照。

| type | 主要字段 | 用途 |
| --- | --- | --- |
| `snapshot` | `nodes`、`pendingQueue`、`failedTasks`、`recentScheduled`、`recentFinalScores`、`serverNow` | 状态刷新与历史恢复 |
| `log` | `message`、`tone` | 操作及集群日志 |
| `scheduled` | `id`、`task`、`nodeName`、`scheduledAt`、`latencyMs`、`profile`、`intentSha256`、`score` | 调度器实际绑定结果 |
| `finalScore` | `finalScore` | 调度器逐节点、逐插件最终评分 |

`scheduled.score` 为 `{total, components}`，用于 HybridScore 明细。
`finalScore` 的结构为：

```ts
interface FinalScoreDecision {
  podKey: string; // namespace/name
  nodes: Array<{
    node: string;
    total: number;
    plugins: Array<{name: string; score: number}>;
  }>;
  bestScore: number;
  bestNodes: string[];
  chosenNode?: string;
  scoredAt: number;
}
```

插件 `score` 已由调度器加权，节点 `total` 为插件分数之和。`chosenNode` 可能在
绑定观测到达后才出现。SSE 类型还保留 `task`、`nodeUpdate`、`failed`；消费者应
忽略未使用的类型及新增字段。完整类型见
`research-platform/apps/scheduler-display/src/types/scheduler.ts`。
浏览器通过 `EventSource` 自动重连，卸载时关闭连接。各层代理须关闭 SSE 缓冲和缓存，
并允许长连接。

## 健康检查、错误与维护方配置

健康地址为 `GET http://10.166.33.36:5173/healthz`。正常包含 `ok: true`、
`schedulerOwner: external`、`schedulerName: hybridscheduler`、`metricsAvailable: true`，
且 `intentError` 和 `lastMetricsError` 为 `null`。`ok: true` 单独表示 HTTP 进程存活，
须结合其他字段判断集群状态。SSE 连通性须单独验证。

非 2xx 响应可能为文本错误，前端读取响应文本提示，不假定所有错误都是 JSON。
后端使用 Node.js 22、Express 和 `@kubernetes/client-node`，以专用 ServiceAccount
kubeconfig 连接集群。门户使用运行中的代理，凭据由本系统维护方保管。

```text
PORT=8080
K8S_NAMESPACE=scheduler-demo
K8S_SCHEDULER_NAME=hybridscheduler
K8S_SCHEDULER_OWNER=external
TEST_POD_IMAGE=docker.io/jolyonjian/apps:cpu-1.0
TEST_POD_COUNT_LIMIT=50
METRICS_POLL_INTERVAL_MS=3000
DEMO_RELEASE_INTERVAL_MS=2000
DEMO_POD_TERMINAL_GRACE_SECONDS=10
```

历史路由 `/api/k8s/scheduler/decisions` 和 `/api/k8s/bindings` 不由当前页面调用。
`K8S_SCHEDULER_OWNER=external` 时 `/bindings` 返回 409，绑定由集群调度器负责。
综合网页接入使用本文列出的四个页面接口。
