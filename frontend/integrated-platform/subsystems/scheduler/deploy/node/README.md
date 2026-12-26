# njupt-p3-2 常驻部署

调度页入口：<http://10.166.33.36:5173/>。

集群监控页入口：<http://10.166.33.36:5173/monitor/>。

前端和 Node.js 展示代理均运行在 njupt-p3-2 的 Docker 中。浏览器通过
Nginx 同源访问 `/api/k8s/` 和 `/api/monitor/`，调度事件流使用不缓冲的 SSE
长连接。展示代理用已有
`scheduler-demo/k8s-scheduler-api` ServiceAccount 连接集群；调度决策仍由
集群中的 `hybridscheduler` 执行。

## 节点选择

2026-10-14 的检查结果：

| 项目 | njupt-p3-1 | njupt-p3-2 |
| --- | --- | --- |
| IP / 登录账号 | 10.166.33.35 / njupt | 10.166.33.36 / p3-02 |
| CPU / 总内存 | 32 核 / 125 GiB | 32 核 / 125 GiB |
| 集群实时 CPU 用量 | 约 2.2 核 | 约 1.4 核 |
| 操作系统可用内存 | 约 110 GiB | 约 99 GiB |
| 根盘可用空间 | 约 763 GiB | 约 628 GiB |
| Kubernetes 污点 | dedicated=metrics:NoSchedule | 无 |
| Docker Compose | 已安装 | 已安装 |
| Node.js（宿主机） | 未安装 | 20.20.2 |

两台都足够。选择 p3-2 是考虑较低的当前 CPU 负载、没有专用监控污点，
且部署工具已齐备。实际代理运行在 Node.js 22 容器内，宿主机 Node 版本不影响运行。

## 文件和服务

```text
/home/p3-02/scheduler-display/
  source/                 项目源码、部署配置与前端构建产物
  runtime/api-build/      后端编译产物、生产依赖和 Dockerfile
  runtime/kubeconfig      专用 ServiceAccount 凭据（600，不入库）
  runtime/compose.env     本机运行路径与端口
```

Compose 项目名为 `scheduler-display`，服务为 `api` 和 `web`。
Nginx 对外监听 5173，后端调试端口 18080 仅绑定 127.0.0.1。
Docker 已设置开机启动，两个容器配置 `restart: unless-stopped`，异常退出自动重启，
机器重启后自动恢复。手动 `compose stop/down` 会停止服务，需手动 `up -d` 恢复。
日志按 10 MB × 3 个文件轮转；后端限 2 核 / 2 GiB，前端限 0.5 核 / 128 MiB。

原有 master 上的展示代理和本机演示页面保留。新入口的前后端运行在 p3-2，
不依赖 master 上的旧展示代理进程；Kubernetes API 和调度器仍在原集群内。

## 更新部署

在本项目根目录运行：

```bash
./deploy-to-node.sh
```

脚本在本机构建调度与监控前端、运行后端测试和编译，安装锁定的生产依赖，再同步源码和
运行产物到 p3-2，应用 Prometheus 只读代理 RBAC，构建后端镜像并等待两个服务健康。
当前生产依赖没有原生模块，
可跨平台同步；脚本发现 `.node` 模块时会停止，提示改在 Linux 上安装。

服务器外部网络无法正常拉取 Docker 镜像，初次部署的 Linux/amd64
`node:22-alpine` 和 `nginx:1.28-alpine` 已在本机下载、校验镜像层 SHA256 后导入。
后续更新使用服务器已加载的镜像。若迁移到其他机器，应先加载这两个镜像，
并保证 Docker 开机启动以及能读取现有专用 ServiceAccount Secret。

## 运维

登录 p3-2 后：

```bash
cd /home/p3-02/scheduler-display/source/deploy/node
docker compose --env-file ../../../runtime/compose.env ps
docker compose --env-file ../../../runtime/compose.env logs --tail 100 api
docker compose --env-file ../../../runtime/compose.env up -d --wait
docker compose --env-file ../../../runtime/compose.env restart api
curl -fsS http://127.0.0.1:5173/healthz
```

`/healthz` 的正常状态应包含 `ok: true`、`schedulerOwner: external`、
`schedulerName: hybridscheduler`、`metricsAvailable: true`。
`intentError`、`lastMetricsError` 应为 `null`。

## 部署验证

2026-10-14 已通过：前端类型检查及生产构建、后端 29 项测试及编译、
页面和静态资源 HTTP 200、健康接口与全部 7 个节点的快照、SSE 实时快照和心跳。
强制结束后端 Node 进程后，Docker 自动重启次数由 0 增至 1，页面接口恢复。
用一个临时 Pod 验证了创建、排队放行、`hybridscheduler` 绑定和逐插件最终评分，
随后通过页面代理接口删除了该测试 Pod。

监控页加入后，部署脚本还会检查 `/monitor/`，并确认 `/healthz` 中的
`prometheusAvailable=true`、`lastPrometheusError=null`。
