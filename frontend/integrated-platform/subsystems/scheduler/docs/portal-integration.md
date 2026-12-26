# 调度算法可视化系统：综合网页接入说明

本系统采用整页跳转：综合网页负责菜单、域名、HTTPS 和 Nginx，本系统团队维护
p3-2 上的展示代理及集群接入。双方直接使用 p3-2 上更新好的源码和门户构建产物，
无需交付 ZIP。本次沿用现有访问方式。

## 服务器上的源码与文件

使用已有 SSH 访问方式连接 `p3-02@10.166.33.36`。项目根目录为
`/home/p3-02/scheduler-display/source/`，以下路径均相对于该目录：

| 内容 | 路径 |
| --- | --- |
| 前端源码 | `research-platform/apps/scheduler-display/src/` |
| 共享配置与样式包 | `research-platform/packages/` |
| 后端源码 | `server/src/` |
| 门户前端构建产物 | `research-platform/apps/scheduler-display/dist-portal/` |
| 生成的 Nginx 接入片段 | `research-platform/dist/portal-config/scheduler-display.conf` |
| 接入配置源 | `research-platform/packages/config/portal_contract.json` |
| 接口文档 | `docs/k8s-backend-contract.md` |

另一组可直接查看或修改源码，也可从自己的服务器通过 `rsync` 获取前端产物。
源码修改后须重新构建，并把产物更新到综合网页的静态目录，页面才会生效。
后端继续由本系统维护；无需复制或启动另一份后端。

## 入口约定

| 内容 | 约定 |
| --- | --- |
| 系统标识 | `scheduler-display` |
| 系统名称 | 调度算法可视化系统 |
| 页面入口 | `/scheduler/` |
| 静态资源 | `/scheduler/assets/` |
| 浏览器接口前缀 | `/scheduler/api/k8s/` |
| 内部后端服务 | `http://10.166.33.36:5173/api/k8s/` |
| 现有演示地址 | <http://10.166.33.36:5173/> |

机器可读配置源为 `research-platform/packages/config/portal_contract.json`，门户构建和 Nginx 生成器
都读取它。修改入口路径时，须重新构建并重新生成代理配置。

集群监控页是同一父页面下的平级入口：

| 内容 | 约定 |
| --- | --- |
| 系统标识 | `cluster-monitor` |
| 页面入口 | `/monitor/` |
| 静态资源 | `/monitor/assets/` |
| 浏览器接口前缀 | `/monitor/api/monitor/` |
| 配置源 | `research-platform/packages/config/monitor_portal_contract.json` |
| 门户构建 | `apps/cluster-monitor/dist-portal/` |

在 `research-platform/` 执行 `pnpm build:monitor:portal`，生成监控页产物和
`dist/portal-config/cluster-monitor.conf`。两个入口共用父页面域名、HTTPS、内网访问
策略和菜单，但各自由独立的静态目录和接口代理路径提供服务。

## 综合网页团队接入步骤

1. 从综合网页服务器检查后端网络：

   ```bash
   curl -fsS http://10.166.33.36:5173/healthz
   ```

   正常包含 `ok: true`、`schedulerName: hybridscheduler`、
   `schedulerOwner: external`、`metricsAvailable: true`。

2. 在综合网页服务器上，将 p3-2 的门户前端产物复制到
   `/var/www/scheduler-display/`。使用已有 SSH 登录权限，例如：

   ```bash
   rsync -az p3-02@10.166.33.36:/home/p3-02/scheduler-display/source/research-platform/apps/scheduler-display/dist-portal/ /var/www/scheduler-display/
   ```

   目标目录须提前创建，并允许操作账号写入。目录应为：

   ```text
   /var/www/scheduler-display/index.html
   /var/www/scheduler-display/assets/...
   ```

3. 从 p3-2 获取生成的接入片段：

   ```bash
   scp p3-02@10.166.33.36:/home/p3-02/scheduler-display/source/research-platform/dist/portal-config/scheduler-display.conf ./scheduler-display.conf
   ```

   将内容加入已有 HTTPS `server` 块，或将文件放到综合网页服务器上的配置目录后
   `include`。这是 `location` 片段，不是独立的 `http` 或 `server` 配置。沿用现有证书。

4. 检查并平滑重载：

   ```bash
   sudo nginx -t
   sudo systemctl reload nginx
   ```

5. 菜单使用普通链接：

   ```html
   <a href="/scheduler/">调度算法可视化系统</a>
   ```

   Vue 综合网页也可用 `<a>`；按钮使用 `window.location.assign('/scheduler/')`。
   进入后的路由由本系统处理。

浏览器始终访问综合网页域名，Nginx 在内部转发请求。HTTP 内部后端不造成 HTTPS
页面混合内容。本系统路径不占用其他子系统公共的 `/api/` 和 `/assets/`。

## Nginx 片段的行为

- `/scheduler` 自动跳转到 `/scheduler/`。
- `/scheduler/` 托管静态页面，刷新时可回退到 `index.html`。
- `/scheduler/assets/` 返回 JS/CSS 文件，缺失文件返回 404。
- `/scheduler/api/k8s/` 去除 `/scheduler` 前缀，转发到 p3-2 的 `/api/k8s/`，
  保留请求方法、JSON 请求体和查询参数。
- SSE 关闭缓冲和缓存，读写超时 3600 秒，持续输出事件和心跳。

如果还有其他负载均衡或代理，应同样允许 SSE 长连接并关闭响应缓冲。

## 页面使用的接口

| 方法 | 综合网页侧路径 | 用途 |
| --- | --- | --- |
| GET | `/scheduler/api/k8s/snapshot?podLimitPerNode=200` | 集群快照 |
| POST | `/scheduler/api/k8s/tasks/burst` | 创建测试 Pod；JSON：`{"count": 10}` |
| POST | `/scheduler/api/k8s/pods/delete` | 删除测试 Pod；JSON：`{"taskId": "scheduler-demo/Pod名称", "confirmed": true}` |
| GET | `/scheduler/api/k8s/events?initial=false` | SSE 状态、绑定结果和评分 |

完整说明见 `docs/k8s-backend-contract.md`。页面自行调用接口，综合网页负责入口和代理。

接入配置的测试结果见 `docs/portal-verification.md`。

## 源码构建与更新

在 p3-2 上或获取源码后的开发环境中执行。推荐 Node.js 22.18+，pnpm 版本见
`package.json` 的 `packageManager`。

**p3-2 推荐使用已有 Node 22 Docker 镜像构建**，避免系统 Node 20 与 pnpm 11 不兼容：

```bash
cd /home/p3-02/scheduler-display/source
bash deploy/node/build-portal.sh
```

脚本检查依赖配置后，使用已安装的前端依赖构建门户，不重启演示或后端服务。
依赖缓存位于当前账号的 `~/.cache/scheduler-display-build/`。
当前锁文件所需依赖已安装并缓存；只修改页面源码时无需外网。
若新增依赖、使用新账号或清空缓存，需要先恢复 npm registry 网络，执行
`PORTAL_INSTALL_MODE=online bash deploy/node/build-portal.sh` 安装新依赖。

如果开发环境已安装 Node 22 和 pnpm，也可直接运行：

```bash
cd /home/p3-02/scheduler-display/source/research-platform
pnpm install --frozen-lockfile
pnpm build:scheduler:portal
```

该命令先做 TypeScript/Vue 类型检查，再构建到 `apps/scheduler-display/dist-portal/`，
同时生成 `dist/portal-config/scheduler-display.conf`。固定使用接入配置中的路径，
不受先前独立部署环境变量影响。

构建完成后，按前面的步骤更新综合网页服务器上的静态文件。只修改 Nginx 配置源时，
可用 `pnpm nginx:portal` 重新生成配置片段。

共享源码修改前请协调并保留备份。`dist/` 是当前 p3-2 演示服务使用的构建目录，
门户构建输出到独立的 `dist-portal/`。运行凭据位于项目源码之外的 `runtime/`，
综合网页接入无需获取这些凭据。

## 可选的离线交付包

日常协作不需要打包。若后续需要离线交付，可执行：

```bash
pnpm package:scheduler:portal
```

ZIP 和外部 SHA256 文件位于项目根目录 `dist/handoff/`。解压结构：

```text
scheduler-display-portal/
  README.md                      本接入说明
  integration.json               入口与后端约定
  SHA256SUMS                     包内文件校验和
  web/                           直接部署的前端文件
  nginx/scheduler-display.conf   Nginx 接入片段
  docs/k8s-backend-contract.md    实际接口说明
  docs/portal-verification.md    交付验证记录
  source/                        源码、共享包及依赖锁文件
```

包中排除依赖、构建缓存、编辑器配置、环境变量文件、SSH 密钥和 kubeconfig。
Kubernetes 凭据留在维护方服务器。

## 双方联调验收

- 菜单跳转、直接访问和刷新 `/scheduler/` 正常，页面样式完整。
- JS、CSS 返回 200 和正确 MIME 类型；缺失资源返回 404。
- 浏览器请求仅指向综合网页域名，接口以 `/scheduler/api/k8s/` 开头。
- 显示全部 7 个节点，SSE 持续推送快照、心跳和日志。
- 用一个临时测试 Pod 验证排队、绑定和逐插件最终评分，完成后删除。
- 综合网页其他页面和现有 p3-2 演示入口继续正常。

页面有显示但无数据时，检查门户到后端的网络及 API 代理路径。
实时更新延迟时，检查 `proxy_buffering` 和长连接超时。
