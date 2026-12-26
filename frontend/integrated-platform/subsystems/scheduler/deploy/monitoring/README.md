# 现有 Grafana 与集群监控

本次复用 `monitoring` 命名空间现有的 Grafana、Prometheus 和持久化卷。
没有安装第二套监控。直接优化原仪表盘，名称与 UID 保持不变。

## 使用入口

- Grafana：<http://10.166.33.36:30300/>
- 当前仪表盘：<http://10.166.33.36:30300/d/StarsL_cn_K8S?refresh=3s>
- 网页每 3 秒刷新，Prometheus 保持原有采集周期。刷新不代表每次都有新样本。
- 默认时间显示为北京时间；网址中的 `refresh`、`timezone` 参数可覆盖保存值。
- 继续使用现有登录账号。另建 `scheduler-viewer` 只读账号，其密码保存在项目外
  `监控部署备份/monitoring-20261026-204901/grafana-viewer-credentials.json`，文件权限 600。

入口是新增的 `grafana-access` NodePort Service，保留原 Grafana ClusterIP 服务。
新增网络策略允许 10.165.0.0/16 和 10.166.0.0/16 访问 Grafana 的 3000 端口；
实际可达范围还取决于集群网络插件是否执行 NetworkPolicy 和宿主机防火墙。
继续使用 Grafana 原有登录认证，没有开启匿名访问。

## 当前仪表盘

服务器上还有另一张 `K8S Dashboard CN 20240513`，UID 为 `StarsL_cn_K8S1`，
入口为 <http://10.166.33.36:30300/d/StarsL_cn_K8S1/k8s-dashboard-cn-20240513>。
它与下述 `StarsL_cn_K8S` 是不同的仪表盘。`current-dashboard-k8s1.json` 保存其最新定义，
按用户要求，已撤销命名空间统计面板加宽，恢复此前布局和列宽。
该页面的汇总条现为六项：工作负载、总 Pod、总节点、就绪节点、正常节点、异常节点。
前两项沿用原查询；就绪依据 Ready=True，正常要求已就绪且无磁盘、内存、进程数或网络压力/未知状态，
异常为总节点中不符合正常条件的节点，并在卡片标题中显示实时原因（例如“异常节点·磁盘压力”）。
控制节点和监控专用节点的用途污点不作为健康异常；卡片文字使用较细的 14px/24px 字号。
不要用 `optimize-current-dashboard.py` 的输出覆盖这张仪表盘。

`current-dashboard.json` 为原仪表盘的优化版本：

- 顶部一行展示 8 个紧凑指标：就绪节点、运行/等待 Pod、未清理失败对象、磁盘压力、主机采集缺失、CPU 申请率和内存申请率。
- 失败对象包含历史记录，与正在运行的任务分开统计。
- 每个节点只占表格一行，分别显示 Ready、磁盘压力、CPU、内存、根盘、活动 Pod 和采集状态。
- 节点表右侧直接展示容器 CPU/内存的使用量、申请量、上限占可分配资源比例，以及运行/等待 Pod 趋势。
- CPU 和内存主图采用 node-exporter 的整机口径；与容器申请量分开展示。
- 缺失数据明确显示“未采集”，不填充为零。保留原 Pod、容器、命名空间、PVC 和节点配置明细。
- 主图采用三列两行：节点 CPU、内存、根盘可用空间、Pod 网络吞吐，以及命名空间 CPU/内存实际用量。
- 常用明细直接展示命名空间资源统计和 CPU 用量最高的 8 个活动 Pod；原有高级明细保留在下方折叠区。
- 命名空间统计面板占 11/24 宽度，名称列左对齐、至少 280px，并自动占用剩余宽度；五个数量列各 50px。较窄窗口通过表内横向滚动保留名称和数量。
- 1920×1080、1600×1000 和 1280×900 下检查布局；桌面首屏可同时查看 8 个指标、完整节点表及 6 张主图，明细表继续向下滚动查看。

`optimize-current-dashboard.py` 从优化前的 API JSON 生成定义：

```bash
python3 deploy/monitoring/optimize-current-dashboard.py /path/to/starsl-before-optimization.json
```

生成的 JSON 可通过 Grafana 仪表盘导入功能覆盖相同 UID，或通过具有写权限的
Grafana API `POST /api/dashboards/db` 导入。数据库位于现有 10Gi PVC，重启保留。
它不是文件 provider 管理的仪表盘，修改 JSON 后需要再次导入。

Grafana 最小刷新间隔来自 Deployment 环境变量：

```bash
kubectl -n monitoring patch deployment grafana --type=strategic \
  --patch-file deploy/monitoring/grafana-refresh-patch.json
```

## Jetson 采集

原有 x86 `node-exporter` DaemonSet 保持原配置。新增 `node-exporter-jetson`，
复用原 ServiceMonitor 和 Service 标签，当前覆盖全部四台 ARM64 Jetson
（jetson-03、04、05、06）。

- 节点为 ARM64。既有镜像代理只提供 AMD64，因此离线导入官方 ARM64 镜像。
- 官方来源：`quay.io/prometheus/node-exporter:v1.9.1`。
- ARM64 manifest SHA256：`2e9d73002adb973441ec1c815a8e7e7c2465f5e535d859d16ee395f2ceb857c7`。
- 本地容器运行时镜像名：`docker.io/library/sd-node-exporter-arm64:v1.9.1`；`imagePullPolicy: Never`。
- OCI 归档保存在项目外备份目录，归档和各镜像层均已校验。
- 使用 hostNetwork、hostPID，以及只读主机挂载采集整机信息。
- 关闭 Jetson 上会阻塞抓取的 thermal_zone 和报错的 cpufreq 采集项；不提供温度、GPU 或频率图。
- jetson-04 持续报告 DiskPressure，但 node-exporter 使用
  `operator: Exists` 容忍所有污点，并以 `system-critical` 级优先级运行，因此不解除
  磁盘压力也可采集。磁盘上的 OCI 镜像已导入该节点的 containerd；`imagePullPolicy`
  仍为 `Never`，迁移或重装节点时必须先重新导入镜像。

镜像导入使用临时、180 秒超时的维护 Pod，完成后已删除，临时下载入口也已移除。
没有清理节点磁盘、变更系统时间或重启业务工作负载。

```bash
kubectl apply -f deploy/monitoring/access.json
kubectl apply -f deploy/monitoring/node-exporter-jetson.json
kubectl -n monitoring get pods -l scheduler-display/monitoring=jetson -o wide
```

## 验证与恢复

已检查 Grafana 登录、只读账号、原仪表盘渲染及 3 秒刷新、主图查询、各节点指标。
Prometheus 中 6 个 node-exporter 目标为 up。集群仍有 7 个节点，04 的资源主图缺失明确提示。

项目外备份：`/Users/onez/Downloads/school/省重点项目/监控部署备份/monitoring-20261026-204901/`。
包含原 Deployment/DaemonSet/Service/NetworkPolicy、原仪表盘 API JSON、文件校验清单和离线镜像。
恢复仪表盘时，用 `starsl-before-optimization.json` 的 `dashboard` 字段通过 Grafana 导入/API
覆盖原 UID。需要撤销新增采集和入口时，仅删除本目录清单创建的
`node-exporter-jetson`、`grafana-access`、`grafana-campus-access`；不要删除旧监控工作负载或 PVC。
需要恢复最小刷新间隔时，用 `kubectl set env deployment/grafana -n monitoring GF_DASHBOARDS_MIN_REFRESH_INTERVAL-`
删除此次新增的环境变量；注意这会触发 Grafana 重载。

紧凑布局修改前的仪表盘备份为
`/Users/onez/Downloads/school/省重点项目/监控部署备份/grafana-before-dense-20261026-212257/dashboard.json`。
该目录还保存三个桌面尺寸及下方明细的检查截图；恢复方法同上，导入其 `dashboard` 字段覆盖相同 UID。
