# Kubernetes 调度器可视化沙箱

给基于 LLM 的混合调度器 `hybridscheduler` 配套的**旁观式**展示页：页面不参与调度决策，只展示集群里调度器实际做了什么（选中哪个节点、各候选节点得了多少分、每个插件贡献多少）。

```text
浏览器 (Vue3 页面)
      │ HTTP + SSE
      ▼
展示代理 k8s-scheduler-api        server/，systemd 常驻 master:18080
      │
      ├── list/watch Pods、Nodes
      ├── metrics-server 读实时用量
      ├── 读 hybridscheduler-intent 配置
      └── 读调度器容器日志（-v=10 的逐插件分数）
```

## 目录

```text
server/            展示代理（Node + TypeScript + Express + @kubernetes/client-node）
research-platform/ Vue3 前端 monorepo
  apps/scheduler-display/   展示页（Vue3 + TS + Tailwind + motion-v）
    src/api assets components views router  按总平台约定的子系统骨架
    src/composables types utils styles      骨架之上的扩展
    src/App.vue  src/main.ts
  apps/cluster-monitor/      Prometheus K8s 监控页（Vue3 + TS + ECharts）
  packages/config/          统一参数 system_config.ts（引擎 IP 等）
  packages/styles/          主题变量
  packages/ui/              调度页与监控页共享面板组件
  deploy/nginx/             反代与静态托管配置
k8s/               集群侧清单：RBAC、Service、命名空间
docs/              文档
deploy-frontend.sh 构建前端并发布给本机 launchd
deploy-server.sh   同步代理源码到 master、构建并重启 systemd
```

## 前端

```bash
cd research-platform
pnpm install
pnpm dev:scheduler      # 开发，http://localhost:5174/
pnpm dev:monitor        # 开发，http://localhost:5175/
pnpm build:scheduler    # 生产构建
pnpm build:monitor      # 监控页构建
pnpm check:classes      # 校验 Tailwind 类名（前缀漏写会导致样式静默失效）
```

本机演示页面由 launchd 服务 `com.local.scheduler-display-frontend` 在 **5173** 端口提供，发布方式：

```bash
./deploy-frontend.sh
```

接入门户时看 `research-platform/deploy/nginx/README.md`，注意 SSE 必须关掉 nginx 缓冲。

## 后端

```bash
./deploy-server.sh      # 需要 sshpass，见脚本头部注释
```

代理在 master 上以 systemd 单元 `scheduler-display-api` 常驻，监听 18080，用专用 ServiceAccount 的 kubeconfig 访问集群，权限收敛为「全集群只读 + 仅 scheduler-demo 命名空间可写」。

## p3-2 常驻部署

前端和展示代理另部署在 **njupt-p3-2（10.166.33.36）**，页面入口：
<http://10.166.33.36:5173/>。Docker 管理服务，异常退出自动重启，开机自动恢复。

```bash
./deploy-to-node.sh
```

节点选择依据、运行目录和运维命令见 [部署说明](deploy/node/README.md)。
监控页入口为 <http://10.166.33.36:5173/monitor/>，数据通过现有 Prometheus
和只读 Kubernetes Service Proxy 获取，详见
[集群监控页说明](docs/cluster-monitor.md)。

## 综合网页接入与服务器协作

入口为 `/scheduler/`，浏览器接口前缀为 `/scheduler/api/k8s/`。另一组直接使用
p3-2 上的源码 `/home/p3-02/scheduler-display/source/`、门户前端产物和 Nginx 片段，
不需要交付包。后端继续由本系统维护。

p3-2 使用已有 Node 22 Docker 镜像直接构建：

```bash
cd /home/p3-02/scheduler-display/source
bash deploy/node/build-portal.sh
```

已安装 Node 22 和 pnpm 的开发环境也可执行：

```bash
cd research-platform
pnpm build:scheduler:portal       # 独立门户构建，不覆盖当前演示产物
pnpm build:monitor:portal         # 生成平级 /monitor/ 入口及 Nginx 片段
```

前端产物为 `research-platform/apps/scheduler-display/dist-portal/`，接入片段为
`research-platform/dist/portal-config/scheduler-display.conf`。配置源为
`research-platform/packages/config/portal_contract.json`。另一组配置自己的综合网页
服务器后，`/scheduler/` 才成为该域名的页面入口。步骤见
[综合网页接入说明](docs/portal-integration.md)。

## 文档

- `docs/项目总览.md`：项目全貌，技术栈、模块、接口、集群资源、关键机制
- `docs/cluster-monitor.md`：监控页入口、Prometheus 查询链、权限、构建与验收
- `docs/k8s-backend-contract.md`：前后端数据契约与环境变量
- `docs/portal-integration.md`：综合网页入口、代理配置和交付说明
- `docs/vue3-migration-plan.md`：Vue3 迁移方案与目录约定

## 历史

前端最初是 React 版，已于 2026-09-21 由 Vue3 版取代。React 版的最后状态保存在 git tag **`react-final`**（提交 `4996575`），需要对照或回退时：

```bash
git show react-final:src/App.tsx
git checkout react-final -- src/
```
