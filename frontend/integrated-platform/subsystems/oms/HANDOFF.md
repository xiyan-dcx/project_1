# OMS-vue 项目交接文档 (Handoff Guide)

本文档面向接手维护、开发与部署 `/home/gaoruiyang/OMS-vue` 项目的研发同学，详细说明项目的前后端代码位置、项目整体架构、环境配置、启动运行方式以及核心诊断流水线的工作机制。

---

## 目录

1. [项目定位与背景](#一项目定位与背景)
2. [前后端代码位置](#二前后端代码位置)
   - [前端部分 (Frontend)](#1-前端部分-frontend)
   - [后端部分 (Backend)](#2-后端部分-backend)
3. [项目整体结构](#三项目整体结构)
4. [系统使用与启动步骤](#四系统使用与启动步骤)
   - [首次环境准备](#1-首次环境准备)
   - [方式一：开发模式（推荐）](#2-方式一开发模式日常开发推荐)
   - [方式二：一体化模式（生产构建）](#3-方式二一体化模式生产部署)
   - [远程访问与端口转发](#4-远程访问与端口转发)
   - [大模型与配置说明](#5-大模型与配置说明)
5. [核心业务流水线与交互协议](#五核心业务流水线与交互协议)
   - [诊断流水线六阶段](#1-诊断流水线六阶段)
   - [前后端核心 HTTP 接口](#2-前后端核心-http-接口)
6. [常用维护命令与注意事项](#六常用维护命令与注意事项)

---

## 一、项目定位与背景

`OMS-vue`（全称 **LLM_NetworkDiag**）是一个基于大语言模型（LLM）的电信网络集群自动故障诊断系统。

* **当前目录**：p3-02 服务器（`10.166.33.36`）上的 `/home/gaoruiyang/OMS-vue`，为独立开发副本（前身为 `/home/gaoruiyang/OMS`，原目录不在 p3-02 上）。目录已用 git 管理。
* **业务主线**：基于 BiAn 的思路，通过“日志解析 -> 特征抽取 -> 构造输入 -> 服务摘要 -> 主机分析 -> 事件诊断”六阶段，对集群节点及日志异常进行多层级根因分析，并生成 Markdown 诊断报告、传播路径和 Mermaid 拓扑图。
* **UI 风格**：遵循“极简 · 黑白 · 克制”设计规范。

---

## 二、前后端代码位置

### 1. 前端部分 (Frontend)

前端基于 **Vue 3 + TypeScript + Vite + Pinia + Element Plus + Lucide 图标 + Mermaid 图表** 构建，采用 SPA 单页架构，代码均位于根目录的 `src/` 中：

| 路径 | 说明 | 核心文件 / 模块 |
|---|---|---|
| `src/views/` | 页面视图组件 | • `OverviewView.vue`：集群运行态势监控大屏（面向非技术/值班人员：集群风险指数、主机风险等级、事件处置状态，支持全屏轮巡与一键通报）<br>• `DiagnosisView.vue`：事件诊断详情页（图表、传播链、主机分析、Markdown 报告展示）<br>• `EventsView.vue`：事件列表管理页（扫描新日志、发起诊断、导出 CSV）<br>• `SettingsView.vue`：大模型连接与密钥配置页<br>• `NotFoundView.vue`：404 页面 |
| `src/components/` | 基础与业务组件 | • `TaskProgress.vue`：浮动任务进度条与状态轮询面板<br>• `ModelSettingsDialog.vue`：模型编辑弹窗组件 |
| `src/components/overview/` | 监控大盘组件 | • `RiskIndexCard.vue`：集群风险指数、7 天趋势与分数构成<br>• `HostRiskMatrix.vue`：主机风险等级方阵<br>• `RiskLevelBadge.vue`：风险等级标记（图标 + 文字 + 边框，不依赖颜色） |
| `src/components/diagnosis/` | 诊断详情专用组件 | • `DiagnosisSummary.vue`：诊断结论与根因卡片<br>• `TopologyPanel.vue`：基于 Mermaid 的集群拓扑图渲染<br>• `PropagationPanel.vue`：故障传播链路图渲染<br>• `HostDetailPanel.vue`：单机详细日志与指标抽屉/面板<br>• `EvidenceList.vue`：证据事实列表<br>• `FindingsList.vue`：异常发现项列表<br>• `TokenUsage.vue`：Token 消耗量统计组件 |
| `src/stores/` | Pinia 状态管理 | • `events.ts`：事件列表缓存、筛选、扫描日志与删除状态<br>• `tasks.ts`：全局诊断异步任务轮询（每 2 秒）与状态更新<br>• `settings.ts`：模型草稿配置、切换模型与持久化提交 |
| `src/api/` | 接口请求与数据处理 | • `client.ts`：基于 Fetch 的底层请求封装（支持 BasePath 适配）<br>• `diagnosis.ts`：事件列表、诊断任务、调度建议、日志扫描 API<br>• `types.ts`：统一 TypeScript 类型定义（`EventRecord`, `DiagnosisResult` 等）<br>• `csv.ts`：事件记录导出为 CSV 逻辑<br>• `risk.ts`：风险指数计算（权重、时效、叠加公式、主机风险、7 天趋势），配有单元测试<br>• `knowledge.ts`：五类根因的通俗说明与处置建议 |
| `src/router/` | 路由配置 | • `index.ts`：前端路由定义（`/overview` 默认首页, `/diagnosis`, `/diagnosis/:id`, `/events`, `/settings`） |
| `src/assets/` | 样式资源 | • `theme.css`：黑白极简风格主题与全局样式变量 |
| `system_config.ts` | 前端系统静态配置 | 默认后端端口 `5001`、轮询间隔 `2000ms`、基础路径规范化函数 |
| `vite.config.ts` | Vite 构建与开发配置 | 开发服务器反向代理设置（`/api` 和 `/experiments/output` 代理到后端 5001 端口）、文件安全访问限制 |

### 2. 后端部分 (Backend)

后端基于 **Python 3.10+** 与 **Flask** 框架开发，采用单进程内存任务管理，直接调度 Python 诊断脚本子进程执行计算：

| 路径 / 文件 | 类别 | 说明 |
|---|---|---|
| `api_server.py` | Web API 入口 | 提供 Flask RESTful 接口（监听 `5001`），负责接收前端请求、扫描日志、派发异步诊断流水线、提供任务轮询及调度建议接口 |
| `serve_all.py` | 统一托管服务 | 生产/构建运行入口（监听 `3000`），内置静态路由同时分发前端编译产物（`dist/`）和后端 `/api/*` 请求 |
| `web_config.py` | 配置存取模块 | 安全读写 `.env` 和 `config.json`，白名单校验模型配置，防止敏感环境变量泄露至前端 |
| `web_support.py` | 支撑与安全模块 | 提供事件目录解析（`EventCatalog`）、路径安全检查（`ProjectFiles`，防止路径穿越）、标识符校验 |
| `diagnosis/` | 核心算法与模型调用 | • `event_diagnoser.py`：事件级综合诊断推理<br>• `device_analyzer.py`：主机级故障分析推理<br>• `llm_summarizer.py`：单服务日志摘要提取（LLM Prompt 封装）<br>• `feature_extractor.py`：日志关键指标与特征工程<br>• `fault_taxonomy.py`：五大根因分类体系定义与映射<br>• `openai_config.py`：云端 DeepSeek / 本地 Qwen 模型连接配置 |
| `scripts/` | 流水线批处理脚本 | 由 `api_server.py` 内部调用的 6 阶段独立 Python 脚本：<br>• `clean_nul_bytes.py`：清洗原始日志 NUL 字符<br>• `parse_dbslogs.py`：解析原始文本日志<br>• `extract_features.py`：特征提取<br>• `build_llm_inputs.py`：构造 LLM 上下文输入包<br>• `run_llm_summary.py`：服务级 Digest 摘要<br>• `run_device_analysis.py`：主机级综合分析<br>• `run_event_diagnosis.py`：事件级根因诊断与生成报告 |
| `data/` | 数据集与场景库 | • `raw/dbsLogs/`：真实集群故障原始日志<br>• `processed/`：预处理/清洗后的日志缓存<br>• `mock/`：合成基准测试数据与规格定义 |
| `experiments/` | 实验基准与输出 | • `baselines/`：真实事件基准标注<br>• `configs/`：E0-E5 实验矩阵配置文件<br>• `output/`：诊断生成的中间特征、结构化 JSON 及 Markdown 最终报告目录 |

---

## 三、项目整体结构

```text
OMS-vue/
├── HANDOFF.md                           # 本交接文档
├── README.md                            # 原项目说明与核心实验命令
├── 开发规范.md                          # UI 与前端代码规范约束
├── package.json                         # 前端依赖配置与 npm scripts
├── vite.config.ts                       # Vite 构建与代理配置
├── system_config.ts                     # 前端系统配置与常量
├── tsconfig.json                        # TypeScript 编译配置
├── pyproject.toml / uv.lock             # Python 环境依赖锁文件（基于 uv）
├── .env.example                         # 模型环境变量配置模板
├── api_server.py                        # 后端独立 API 服务 (端口: 5001)
├── serve_all.py                         # 前后端一体化托管服务 (端口: 3000)
├── web_config.py                        # 后端配置读写安全模块
├── web_support.py                       # 后端目录扫描与路径安全校验
│
├── src/                                 # 【前端源代码目录】
│   ├── main.ts                          # 前端入口：挂载 Vue、Pinia、Router、Element Plus
│   ├── App.vue                          # 顶层应用组件（包含顶部导航栏与全局任务进度栏）
│   ├── router/                          # 前端路由 (index.ts)
│   ├── views/                           # 页面视图 (DiagnosisView, EventsView, SettingsView)
│   ├── components/                      # 公共组件 (TaskProgress, ModelSettingsDialog)
│   │   └── diagnosis/                   # 诊断报告子组件 (拓扑、传播链、单机详情、摘要等)
│   ├── stores/                          # Pinia 状态管理 (events, settings, tasks)
│   ├── api/                             # API Client 与请求方法定义
│   └── assets/                          # 全局样式主题 (theme.css)
│
├── diagnosis/                           # 【核心诊断逻辑与模型封装】
│   ├── event_diagnoser.py               # 事件级诊断器
│   ├── device_analyzer.py               # 主机分析器
│   ├── llm_summarizer.py                # 服务级 LLM 摘要
│   ├── feature_extractor.py             # 特征抽取逻辑
│   ├── fault_taxonomy.py                # 故障分类学定义
│   └── openai_config.py                 # OpenAI 兼容客户端加载
│
├── scripts/                             # 【流水线执行与批处理脚本】
│   ├── parse_dbslogs.py                 # 阶段 1：日志解析
│   ├── extract_features.py              # 阶段 2：特征提取
│   ├── build_llm_inputs.py              # 阶段 3：构建 LLM Prompt 输入
│   ├── run_llm_summary.py               # 阶段 4：执行服务摘要
│   ├── run_device_analysis.py           # 阶段 5：执行主机分析
│   ├── run_event_diagnosis.py           # 阶段 6：执行事件诊断与渲染 Markdown
│   └── clean_outputs.py                 # 清理历史产物工具
│
├── data/                                # 【数据目录】
│   ├── raw/dbsLogs/                     # 真实事件原始日志（只读）
│   ├── processed/                       # 清洗后日志数据
│   └── mock/                            # 模拟场景测试集
│
├── experiments/                         # 【实验与输出目录】
│   ├── baselines/                       # 真实基线与标准标签
│   ├── configs/                         # 实验配置文件
│   └── output/                          # 诊断产生的结果（前端直接消费此目录静态结果）
│       ├── parse/                       # 解析后 JSON
│       ├── feature-extract/             # 特征提取报告
│       ├── input-build/                 # LLM 输入
│       ├── digest/                      # 服务摘要结果
│       ├── device-analysis/             # 主机分析 JSON
│       └── event-diagnosis/             # 事件诊断 JSON、Markdown 与 Mermaid 图
│
└── tests/                               # 后端单元测试用例
```

---

## 四、系统使用与启动步骤

### 1. 首次环境准备

在项目根目录 `/home/gaoruiyang/OMS-vue` 下执行：

```bash
cd /home/gaoruiyang/OMS-vue

# 1. 安装前端 Node 依赖
npm install

# 2. 同步 Python 虚拟环境与依赖 (uv)
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
uv sync
```

---

### 2. 方式一：开发模式（日常开发推荐）

支持前端热更新，前后端服务解耦运行。需要启动 **两个终端**：

#### 终端 1：启动 Python Flask API 后端
```bash
cd /home/gaoruiyang/OMS-vue
uv run python api_server.py
```
* 监听地址：`0.0.0.0:5001`（所有网卡）

#### 终端 2：启动前端 Vite 开发服务器
```bash
cd /home/gaoruiyang/OMS-vue
npm run dev
```
* 监听地址：`http://0.0.0.0:3000`
* 前端已配置自动代理，会将 `/api/*` 和 `/experiments/output/*` 转发给后端的 `5001` 端口。

#### 浏览器访问
服务器本机打开 **`http://127.0.0.1:3000`**，内网其他机器打开 **`http://10.166.33.36:3000`**。

---

### 3. 方式二：一体化模式（生产部署）

构建前端为静态文件后，由 Python 统一在 3000 端口服务静态网页与 API，**无需单独运行 `npm run dev`**：

```bash
cd /home/gaoruiyang/OMS-vue

# 1. 编译前端产物至 dist/ 目录
npm run build

# 2. 启动统一托管服务
uv run python serve_all.py
```
* 监听地址：`0.0.0.0:3000`（所有网卡）
* p3-02 上的常驻服务运行在 tmux 会话 `oms` 中（`tmux attach -t oms`）。修改后端 Python 代码后需在该会话中 Ctrl+C 并重新运行 `uv run --no-sync python serve_all.py`；只改前端时重新 `npm run build` 即可。

---

### 4. 远程访问与端口转发

服务默认监听所有网卡，内网可直接访问 **`http://10.166.33.36:3000`**。接口没有登录鉴权，能访问该端口的人都可以修改模型配置、发起诊断和删除诊断产物；只想本机访问时，启动前设置 `OMS_HOST=127.0.0.1`。

不能直连时，在本地 PC（PowerShell 或 Terminal）上使用 SSH 端口转发映射：

```powershell
# 映射服务器 3000 端口到本地电脑 15001 端口
ssh -N -L 15001:127.0.0.1:3000 gaoruiyang@10.166.33.36
```
建立连接后，在本地电脑浏览器访问：**`http://127.0.0.1:15001`**

---

### 5. 大模型与配置说明

* **纯浏览模式**：仅查看历史事件与诊断报告时，**完全不需要配置 API Key**。
* **执行在线诊断模式**：
  * 可以在根目录配置 `.env`（由 `.env.example` 复制）：
    ```bash
    DEEPSEEK_API_KEY=your_key_here
    DEEPSEEK_BASE_URL=https://api.deepseek.com
    DEEPSEEK_MODEL=deepseek-chat
    ```
  * 也可直接在 Web 界面右上角进入 **「系统设置」**，在界面中直接填入并保存模型配置（密钥安全落盘，不会泄露给前端 localStorage）。

---

## 五、核心业务流水线与交互协议

### 1. 诊断流水线六阶段

当用户在前端事件列表勾选事件并点击“开始诊断”时，后端 `api_server.py` 会在后台独立线程中通过系统解释器顺序执行以下命令：

```text
1. Parse (日志解析)
   scripts/parse_dbslogs.py --event-dir data/raw/dbsLogs/{event_id}

2. Feature (特征提取)
   scripts/extract_features.py --event-dir experiments/output/parse/parsed/{event_id}

3. Input-Build (构建 LLM 输入包)
   scripts/build_llm_inputs.py --features-report ...

4. Digest (服务级摘要抽取)
   scripts/run_llm_summary.py --input-dir ... --workers 4

5. Device-Analysis (主机级异常分析)
   scripts/run_device_analysis.py --digest-dir ... --workers 3

6. Event-Diagnosis (事件级根因诊断与报告渲染)
   scripts/run_event_diagnosis.py --device-analysis-dir ...
```
最终在 `experiments/output/event-diagnosis/{event_id}/` 生成：
- `event_diagnosis.json`：包含根因分类、置信度、传播步骤与证据。
- `event_diagnosis.md`：图文并茂的 Markdown 最终报告（嵌入 Mermaid 拓扑图）。

### 2. 前后端核心 HTTP 接口

| 接口 | 方法 | 功能描述 |
|---|---|---|
| `/api/events` | GET | 获取事件列表及已完成诊断的索引数据（含 `record_id`、报告相对 URL） |
| `/api/scan-new-logs` | POST | 扫描 `data/raw/dbsLogs/`，发现尚未导入的新事件 |
| `/api/run-diagnosis` | POST | 发起批量诊断任务，入参 `{ event_ids: [...] }`，返回 `task_id` |
| `/api/task/<task_id>` | GET | 查询后台诊断流水线的执行进度（0-100%）、状态与日志消息 |
| `/api/task/<task_id>/stop` | POST | 停止排队或运行中的任务：终止当前阶段子进程，状态变为 `stopped`，已完成阶段的产物保留 |
| `/api/tasks` | GET | 获取任务状态列表（页面刷新后恢复跟踪）；任务持久化在 `experiments/output/web-tasks.json`，服务重启前未完成的任务标记为失败 |
| `/api/event/<event_id>` | DELETE | 删除指定事件的普通诊断产物（不删除原始日志），同时清除其处置状态 |
| `/api/event/<event_id>/status` | POST | 设置普通事件的处置状态，入参 `{ status: "open" \| "acknowledged" \| "resolved" }`；状态保存在 `experiments/output/event-status.json`，首次标记“已恢复”的时间作为 `resolved_at` 保留 |
| `/api/scheduling-advice` | POST | 调用 LLM 针对已诊断事件生成 Kubernetes 调度决策建议 |
| `/api/config` | GET / POST | 查询及更新当前生效的大模型配置 |
| `/experiments/output/*` | GET | 静态资源接口，直接读取生成的 JSON、Markdown 报告及主机分析详情 |

---

## 六、常用维护命令与注意事项

### 1. 质量保证与测试
```bash
# 前端 TypeScript 编译与类型检查
npm run typecheck

# 前端 ESLint 规范检查
npm run lint

# 前端单元测试 (Vitest)
npm test

# 后端 Python 单元测试 (unittest)
uv run python -m unittest discover -s tests -p 'test_*.py'
```

### 2. 端口被占用时的灵活切换
如果 3000 或 5001 端口已被占用，可通过环境变量无缝切换：
```bash
# 开发模式下自定义端口：
OMS_PORT=5002 uv run python api_server.py
OMS_ENGINE_URL=http://127.0.0.1:5002 npm run dev

# 一体化模式下自定义端口：
OMS_PORT=3001 uv run python serve_all.py
```

### 3. 数据安全与隔离注意事项
- **独立副本原则**：本副本位于 `/home/gaoruiyang/OMS-vue`，严禁修改或杀死原 `/home/gaoruiyang/OMS` 的运行进程与数据。
- **凭证保护**：`.env` 中的 API Key 不会通过前端接口回显，前端组件亦禁止在 localStorage 中明文存储密钥。
- **只读检查**：在存放原目录的机器上执行 `python3 -B scripts/verify_original_unchanged.py` 可验证原项目文件哈希完好无损；p3-02 上没有原目录，运行会把所有文件报告为缺失。
