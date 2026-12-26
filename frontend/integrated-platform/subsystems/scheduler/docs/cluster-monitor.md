# Kubernetes 集群监控页

监控页与调度页是门户中的两个平级入口：

| 场景 | 页面 | 浏览器接口前缀 |
| --- | --- | --- |
| p3-2 独立入口 | `http://10.166.33.36:5173/monitor/` | `/api/monitor` |
| 门户入口 | `/monitor/` | `/monitor/api/monitor` |
| 调度页保持 | `/scheduler/` | `/scheduler/api/k8s` |

页面使用 Vue 3、TypeScript、Vite、Tailwind、现有 `sd-*` 主题和 Apache
ECharts。数据来自 `monitoring/prometheus-k8s`，不创建第二套监控，也不把
Grafana iframe 嵌入页面。

## 开发与构建

```bash
cd research-platform
pnpm install
pnpm dev:monitor
pnpm build:monitor
pnpm check:monitor:classes
pnpm build:monitor:portal
```

独立构建默认挂在 `/monitor/`。本地 Vite 默认请求 p3-2 后端；如需连接本地展示代理，
可以用构建环境变量覆盖：

```bash
VITE_MONITOR_API_BASE=http://127.0.0.1:18081/api/monitor pnpm dev:monitor
```

门户产物位于 `apps/cluster-monitor/dist-portal/`，Nginx 片段生成到
`dist/portal-config/cluster-monitor.conf`。父级页面只需增加一个指向 `/monitor/`
的菜单项，门户自己的路由和认证方式不变。

## 数据链路

```text
浏览器 -> /api/monitor/dashboard -> Node.js 查询服务
                                      -> Kubernetes Service Proxy
                                      -> monitoring/prometheus-k8s:9090
```

Prometheus 保持 `ClusterIP`。监控接口不接收 PromQL，浏览器只能使用固定查询目录、
固定时间范围 `15m/1h/6h/24h/7d` 和经过校验的节点、命名空间、Pod 参数。

接口：

```text
GET /api/monitor/dashboard?range=1h&node=&namespace=&pod=&end=
GET /healthz
```

`/healthz` 保留原有调度代理字段，并增加 `prometheusAvailable` 和
`lastPrometheusError`。查询结果按参数缓存 3 秒并合并并发请求；Prometheus 暂时失败时
返回最近一次成功数据并设置 `meta.stale=true`，没有缓存时返回 503。

安装最小 Service Proxy 权限：

```bash
kubectl apply -f k8s/monitoring-rbac.yaml
kubectl auth can-i get 'services/http:prometheus-k8s:9090' --subresource=proxy \
  -n monitoring --as=system:serviceaccount:scheduler-demo:k8s-scheduler-api
```

应该输出 `yes`；该账号对其它服务和 `monitoring` 命名空间 Pod 的写操作仍应返回 `no`。

## 页面内容

- 8 个汇总卡片：就绪节点、运行/等待/历史失败 Pod、压力节点、采集缺失、CPU 和内存申请率。
- 节点健康表：Ready、压力状态、整机 CPU/内存/硬盘、申请量、上限、运行 Pod 和采集状态。
- 6 个主趋势图及运行/等待 Pod 趋势。
- 命名空间资源表与 CPU 用量最高的 8 个 Pod。
- 节点、命名空间和 Pod 下钻。筛选条件写入 URL，刷新和浏览器后退会恢复。
- 默认时间范围 `1h`、刷新 `10s`。页面隐藏时暂停轮询，重新可见时立即刷新。

jetson-04 当前保留 `DiskPressure`，但 node-exporter 通过全污点容忍和系统关键优先级
正常运行；页面会同时显示磁盘压力和实际 CPU、内存、硬盘数据。缺失值仍严格显示
“未采集”，不会填充为零。

## 验证

```bash
cd server
npm test
npm run build

cd ../research-platform
pnpm --filter @research/scheduler-display build
pnpm --filter @research/cluster-monitor build
pnpm --filter @research/scheduler-display check:classes
pnpm --filter @research/cluster-monitor check:classes
pnpm build:monitor:portal
```

部署后检查：

```bash
curl -fsS http://10.166.33.36:5173/healthz | jq '{prometheusAvailable,lastPrometheusError}'
curl -fsS 'http://10.166.33.36:5173/api/monitor/dashboard?range=1h' \
  | jq '{summary,nodes:(.nodes|length),stale:.meta.stale}'
curl -I http://10.166.33.36:5173/monitor/
```
