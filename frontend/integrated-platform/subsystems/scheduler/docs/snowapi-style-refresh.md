# 前端 SnowAPI 浅色改造与本地审阅

本次将深色监控页统一为白底、浅灰面板、深色文字，保留成功、等待、失败以及 CPU、内存的颜色区分。任务队列、评分历史、失败原因、节点资源、日志和任务飞行展示保留原有业务接口。

## 备份与恢复

修改前已复制当时磁盘中的前端源码、配置、共享包、部署说明及两套构建产物，保留未提交和未跟踪的前端文件。备份目录为：

```text
/Users/onez/Downloads/school/省重点项目/前端备份/scheduler-display-before-snowapi-20261025-151921/
```

目录内有 Git 状态、前端改动记录、`SHA256SUMS.json`、备份元数据和 `恢复说明.md`。67 个文件的 SHA256 已逐一核验，并在交付前再次核验。排除了依赖目录、Git 内部目录、编辑器缓存和凭据。按恢复说明覆盖清单内的源码或分别恢复两套产物；此次新增文件也需要按说明处理，恢复不操作后端。

## 本地查看

从项目根目录执行：

```bash
VITE_BASE_PATH=/ VITE_ENGINE_API_BASE=/api/k8s pnpm --dir research-platform build:scheduler
pnpm --dir research-platform build:scheduler:portal
pnpm --dir research-platform check:classes dist dist-portal
pnpm --dir research-platform preview:scheduler:review
```

- 独立页面：`http://127.0.0.1:5174/`
- 模拟门户入口：`http://127.0.0.1:5174/scheduler/`
- 默认仅监听本机。端口被占用时使用 `SD_PREVIEW_PORT=其他端口` 启动预览。
- 预览代理按共享 `portal_contract.json` 转发 p3-2 的快照、SSE、创建和删除请求。创建、删除按钮会操作真实集群，请确认当前页面连接的是预期环境；预览服务器只监听本机。
- 当前使用 Node HTTP 代理模拟门户路径和流式转发，本机未安装 Nginx；没有执行正式综合网页服务器的 Nginx 部署检查。

两套产物分别在 `research-platform/apps/scheduler-display/dist/` 和 `dist-portal/`。本次没有发布到 p3-2，没有修改其运行中的源码、页面或后端服务。

## 后续统一样式的位置

| 位置 | 用途 |
| --- | --- |
| `research-platform/packages/styles/theme.css` | 唯一主题入口：`--sd-*` 颜色、字体、间距、圆角和动效令牌 |
| `research-platform/packages/styles/fonts/` | 本地 Public Sans 400/500 及 SIL OFL 许可证；两套构建均附许可证 |
| `research-platform/apps/scheduler-display/src/styles/index.css` | 本系统根节点内的组件规则与响应式布局 |
| `research-platform/apps/scheduler-display/src/components/ui/` | 面板、按钮、状态标签、空状态；使用 `data-slot` 和变体属性 |
| `research-platform/apps/scheduler-display/src/lib/motion.ts` | 180/240/320ms 和统一缓出曲线，数值与主题 CSS 令牌对应 |
| `research-platform/apps/scheduler-display/src/composables/useMotionPreferences.ts` | 系统减少动态效果设置 |
| `research-platform/apps/scheduler-display/scripts/preview-review.mjs` | 本地审阅服务器，静态页面及只读数据代理 |

不在业务组件添加调色板颜色、渐变、发光或弹簧。Tailwind 保留 `sd-` 前缀、关闭全局 preflight，工具类限定在 `.sd-root` 内。普通交互 180ms、内容淡入 240ms、任务飞行 320ms。减少动态效果时渲染静态分支并完成飞行队列，进度条立即更新。

1440px 起保留 280px 队列、360px 评分及自适应节点三栏；1024～1439px 两栏且节点占下一整行；更窄时按业务顺序纵向排列。节点容器达到 680px 时使用两列卡片。

门户约定保持不变：页面 `/scheduler/`、资源 `/scheduler/assets/`、浏览器 API `/scheduler/api/k8s/`。完整接入说明仍见 `portal-integration.md`。

## 本次验证记录

- 独立页和门户页均通过 Vue/TypeScript 检查、生产构建及类名检查；扫描覆盖 13 个 Vue 文件及两套 CSS 产物。
- Chrome 检查了 1920、1440、1280、768、390px；包括长任务名称、长节点名称、长失败原因，无整页横向溢出。
- 浏览器拦截响应覆盖空队列、初始连接失败、SSE 断线重连、缺失实时指标、评分历史、创建成功/失败、删除取消/成功/失败、只读 Pod 和键盘焦点。这些测试不写入真实集群。
- 本地 SSE 测试覆盖正常飞行、减少动态效果、飞行中切换设置和重新启用动画，后续任务均继续展示。
- 真实集群的两个入口均显示 7 个节点，快照和 SSE 正常；门户入口直接打开、刷新、资源路径及同源 API 前缀通过验证。
- 已检查有文字的元素、状态标签及数字颜色；真实页面本次检查的最低文字对比度约 6.1:1，最高字重 500。检查不包含禁用控件及图标。
- 将标题、正文、按钮放到 `.sd-root` 外，与未加载样式的页面比较，未发现组件样式泄漏；浏览器无新增 JavaScript 异常。
- 代码扫描未发现业务组件中的硬编码颜色、旧渐变发光、背景模糊、弹簧或分散的飞行动画时长。

本地审阅截图和检查报告保存在项目根目录的 `dist/snowapi-review/`（Git 忽略）：`before-after.png` 是同一组测试数据的新旧对照，`after-live-1920.png`、`after-live-390.png` 是读取真实集群的新版截图，另有各尺寸截图及 JSON 检查记录。截图反映检查时的数据。

## 节点 Pod 资源展开

各节点卡片下方新增“展开全部 Pod 资源”按钮，展开后可滚动查看名称及 CPU、内存申请量，再次点击恢复原来的紧凑展示。各节点独立控制。已有完整数据的节点直接展开；默认 200 条不足时，使用现有 `/snapshot?podLimitPerNode=-1` 接口按需读取完整数据，不需要修改服务器。展开期间 Pod 数量变化会重新读取，收起后再展开也会重新读取。大列表采用虚拟滚动，避免一次挂载上万个条目；读取失败可重试。删除仍沿用原有确认流程及权限约定。

已验证桌面独立页与 390px 门户页的展开、收起、独立状态、键盘操作、加载失败重试以及滚动到第 10005 个测试 Pod。真实 master 节点的 12472 个 Pod 已成功读取和浏览，全程只发送 GET 请求。记录见 `dist/snowapi-review/pod-details-check.json`。

### 命名空间分级、搜索和排序

展开节点后按命名空间分组，默认折叠，按 Pod 数量从多到少排列。分组摘要显示全部 Pod 数量及 CPU、内存申请量合计。点击某组展开 Pod 名称、CPU 申请量、内存申请量表格；每组独立滚动，并采用虚拟渲染。

支持按 Pod 名称或命名空间搜索，自动展开匹配的分组；清空搜索恢复折叠概览。搜索时同时显示匹配数与分组总数，资源合计保持整个命名空间的数值，并用文字提示。排序在各组内生效，可选择名称、CPU 从高到低、内存从高到低。小数最多保留 6 位，避免将 0.001c 等申请量显示成 0。删除操作继续沿用原有确认流程。

分组表格位于 `src/components/PodNamespaceTable.vue`。普通节点数据更新不会重复触发全量读取；只有展开、节点变化或 Pod 总数变化才按需请求完整快照。命名空间数量变化时，非搜索状态下已展开的其他分组仍保持原状态。

已验证桌面独立页与手机门户页的分组、合计、搜索、排序、空搜索结果、失败重试、键盘折叠、各节点独立状态，以及滚动到第 10005 个测试 Pod，无页面横向溢出或新增脚本异常。真实 master 的 12472 个 Pod 分为 7 个命名空间。记录及截图为 `dist/snowapi-review/namespace-check.json`、`namespace-1920.png`、`namespace-390.png`、`namespace-live.png`。此前的 `pod-details-check.json` 为增加命名空间分级之前的记录。

收起状态的节点卡片统一为 373px 高度并占满所在网格列宽，因此不同节点的卡片边界对齐；展开后保留至少相同高度，并按命名空间内容自然增高。
