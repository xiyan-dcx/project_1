# OMS Vue / LLM_NetworkDiag

基于 LLM 的电信网络集群自动故障诊断项目。

## OMS Vue 独立副本

本目录为 p3-02 服务器（`10.166.33.36`）上的 `/home/gaoruiyang/OMS-vue`，是从原 `/home/gaoruiyang/OMS` 复制出的独立开发副本；原目录不在 p3-02 上，不要修改或停止它。按用户要求，副本页面入口使用 3000；如同机已有其他服务占用此端口，二者不能同时监听，应选择其他端口，不要自动终止其他服务。前端直接位于 `src/`，配置文件位于根目录，不设置 `frontend/` 或跨系统公共包。

本目录已用 git 管理（2026-10-22 建立基线提交）。`data/raw/`、`data/processed/`、`experiments/output/`、`.env` 和 `config.json` 不入库。

技术栈：Vue 3 + TypeScript、Vite、Vue Router、Pinia、Element Plus、Lucide、Mermaid。界面采用品牌色与语义色，保持克制的表面层级；布局与工程规范见 [开发规范.md](开发规范.md)，最新配色约定见 `docs/notes/plan.md`。

### 外观主题

顶部标题栏最右侧的月亮/太阳按钮可立即切换浅色与深色，所有页面与全屏大屏共用当前主题。首次访问跟随系统外观；手动切换后，浏览器仅在 `localStorage` 的 `oms-theme` 中保存 `light` 或 `dark`，刷新后沿用。删除该键并刷新可恢复跟随系统；未保存偏好时，系统外观变化会实时生效。存储不可用时仍可在当前页面切换。

浅色保持品牌蓝与原有语义色；深色使用深蓝灰表面、青蓝交互色和提亮的语义色。入口内联脚本在样式加载前应用主题，避免深色偏好下先显示浅色。Element Plus 浮层和 Mermaid 拓扑同步换色，不需要刷新或重新诊断。

### 当前验证状态

2026-10-22 维护修复与风险指数上线后（见 `docs/notes/plan.md`）：类型检查、lint、54 项前端测试、43 项 Python 测试和生产构建均已通过。以下为此前记录。

用户已通过 SSH 反向代理完成前端依赖安装。2026-10-11 模型设置表格优化后，类型检查、lint（0 错误、0 警告）、39 项前端测试和生产构建均已通过，构建产物位于 `dist/`。新增浏览器用例已通过发现及独立类型/lint 检查，但本机缺少 Playwright Chromium，实际执行阻塞在浏览器启动；浏览器验收、Lucide 弃用迁移及依赖漏洞审计仍待完成，不能作为全部验收通过的发布版本。构建仍提示部分分块大于 500 kB。副本 Python 环境仍需独立复验；未自动调用真实模型。

此前已通过 36 项 Python 测试，实际目录的 164 个资源 URL 均响应 200；原 OMS 的 4,871 个文件哈希复核无变化。历史网络阻塞与最新验证结果见 [迁移验证记录](docs/migration-verification.md)。

### 安装和开发

以下命令均从本副本根目录执行。需要 Vite 8 支持的 Node.js（20.19+ 或 22.12+，p3-02 当前为 20.20.2）及 uv（位于 `~/.local/bin/uv`）。前端依赖版本以 `package.json` 中的范围和 `package-lock.json` 为准，不再使用 `latest`；升级大版本时应单独修改并回归测试。

```bash
cd /home/gaoruiyang/OMS-vue
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
npm install
uv sync
```

uv 不读取 pip 的镜像配置；如需该镜像，新终端也应设置 `UV_DEFAULT_INDEX`。npm 已按用户要求切换至 npmmirror，仍需服务器能实际连接镜像。

不复制原项目的 `.env` 或 `config.json`。浏览已有结果无需模型密钥；真正运行诊断前，在“系统设置”中填写并保存副本模型配置。密钥不应出现在 `VITE_*` 环境变量或 `system_config.ts` 中。

系统设置采用模型表格 + 编辑弹窗：表格集中显示服务、Base URL、模型名称和密钥填写状态，通过单选切换诊断模型。点击“编辑”或“配置自定义模型”后，弹窗的“应用到草稿”只更新当前页面；取消不改变草稿，只有“保存配置”才提交后端。“放弃修改”恢复最近读取或保存的值，“恢复默认”须确认且仍需保存。连接限制说明默认折叠，各行可独立测试连接，不会切换选用项或调用推理。

当前接口固定支持 DeepSeek、Qwen 4-bit、Qwen 8-bit 和一个自定义配置位；自定义模型名称可编辑，Qwen 预设名称及 Bearer EMPTY 固定。此次优化保持原有扁平配置协议，不支持任意新增/删除模型记录，这需要后续扩展后端配置存储与推理读取逻辑。

开发模式：终端一启动 API 后端，默认监听 `0.0.0.0:5001`（此模式不要运行 serve_all.py）：

```bash
uv run python api_server.py
```

终端二启动前端，默认监听 `0.0.0.0:3000`：

```bash
npm run dev
```

服务器本机访问 `http://127.0.0.1:3000`，内网其他机器访问 `http://10.166.33.36:3000`。Vite 将 API 和结果资源代理到副本的 5001，不连接原 OMS。

后端地址通过 `OMS_ENGINE_URL` 覆盖 Vite 代理；端口和绑定地址通过 `OMS_PORT`、`OMS_HOST` 配置后端。例如使用其他空闲端口时，两侧应一致配置。

**监听与鉴权**：按用户要求，后端默认监听所有网卡（`0.0.0.0`），便于内网直接访问。接口没有登录鉴权，能访问该端口的人都可以修改模型配置、发起诊断和删除诊断产物。只想本机或通过 SSH 隧道访问时，启动前设置 `OMS_HOST=127.0.0.1`。

### 构建与子路径部署

```bash
npm run typecheck
npm run lint
npm test
npm run build
uv run python serve_all.py
```

构建产物位于根目录 `dist/`。构建模式只需运行 `serve_all.py`，页面和 API 均在 3000 端口（默认监听 `0.0.0.0`），不要同时启动 `npm run dev`。`OMS_PORT` 可覆盖默认端口，`OMS_HOST` 可限制监听地址；旧 `/diagnosis_viewer.html` 地址自动跳转到监控大盘。Flask 不公开项目目录。

当前 p3-02 上的常驻服务运行在 tmux 会话 `oms` 中。修改后端代码后需在该会话中按 Ctrl+C 并重新运行 `uv run --no-sync python serve_all.py`；只改前端时重新 `npm run build` 即可，无需重启。

内网可直接打开 `http://10.166.33.36:3000`。如果所在网络不能直连该地址，可在本地 PowerShell 或终端建立隧道并保持连接：

```powershell
ssh -N -L 15001:127.0.0.1:3000 gaoruiyang@10.166.33.36
```

然后打开 `http://127.0.0.1:15001`。

如挂载在 `/oms/`，前后端必须使用相同基础路径；API 和结果路径仍保持根路径：

```bash
OMS_BASE_PATH=/oms/ npm run build
OMS_BASE_PATH=/oms/ uv run python serve_all.py
```

浏览器用例完全拦截业务请求，不会调用真实模型：

```bash
npx playwright install chromium
npm run test:browser
uv run python -m unittest discover -s tests -p 'test_*.py'
```

若 3000 已有服务运行，请勿终止或复用它；浏览器测试可使用其他空闲端口启动隔离的前端，测试结束后会自动退出：

```bash
OMS_BROWSER_PORT=3100 npm run test:browser
```

### 使用边界

- 实验结果使用独立记录 ID，可查看和导出，不通过普通事件接口删除、重新诊断或请求调度建议。
- 清空操作仅删除普通诊断产物，保留原始日志和实验结果。
- 诊断任务由单进程管理，状态同时写入 `experiments/output/web-tasks.json`；服务重启后可查看历史任务，重启前未完成的任务标记为失败（已中断）。页面切换/面板收起不停止轮询。运行中的任务可在进度面板点击“停止任务”：当前阶段子进程被终止，已完成阶段的产物保留。不使用多进程 worker 部署。
- `/models` 测试由浏览器直接请求，不代表推理成功；浏览器中的 localhost 指向访问者电脑，可能受到 CORS 或混合内容限制。
- 历史实验配置中可能仍有旧机器的绝对路径；本次 Web 普通诊断链路使用副本相对路径。执行旧实验脚本前需检查配置，不自动重跑实验。
- 原目录隔离审计位于 `docs/isolation-audit/`；接口与验收说明见 [docs/frontend_handoff.md](docs/frontend_handoff.md)。

### 集群风险指数

监控大盘的“集群风险指数”（0–100，越高越危险）给非技术值班人员看，计算逻辑在 `src/api/risk.ts`：

- 只统计主流程的真实事件（`suite` 为空且 `source` 为 `real`）；页面上可勾选“包含实验与模拟数据”用于演示。
- 每个未恢复事件的单项风险 = 100 × 故障性质 × 影响范围 × 置信度 × 时效。故障性质：掉电 1.0、网络隔离 0.9、磁盘 0.8、进程 0.6、配置 0.4；影响范围 = 0.5 + 0.5 × 受影响主机数 ÷ 该事件主机数（`unknown_host` 等占位不计）；置信度：高 1.0、中 0.8、低 0.6；时效：故障后 24 小时内为 1，之后每 3 天减半，最低 0.3。
- 多个事件按 100 × (1 − ∏(1 − 单项 ÷ 100)) 叠加。0–19 低，20–49 关注，50–79 高，80–100 严重。
- 发生时间取日志最后时间戳；日志没有时间戳时用诊断时间代替，页面会注明“估计”。
- 主机风险：发源主机计单项风险，受波及主机计一半，再按同一公式叠加。
- 处置状态在大盘“重点故障通报与处置”中修改（待处置 → 处置中 → 已恢复，可重新打开），保存在 `experiments/output/event-status.json`。已恢复事件从恢复时刻起不再计入，7 天趋势据此回溯计算。
- 权重为初始默认值，调整时只需修改 `src/api/risk.ts` 顶部常量并同步 `src/api/risk.test.ts`。

可只读复核原项目文件是否改变。该命令读取 `/home/gaoruiyang/OMS`，只能在存放原目录的机器上运行；p3-02 上没有原目录，运行会把所有文件报告为缺失：

```bash
python3 -B scripts/verify_original_unchanged.py
```

## 项目概览

- 参考 BiAn 的三阶段思路，当前主线已经跑通：
  `parse -> feature -> input-build -> digest -> device-analysis -> event-diagnosis`
- 当前阶段处于阶段二，重点是：
  - 扩展 mock benchmark
  - 补齐 E0-E5 实验矩阵
  - 沉淀可直接展示和写论文的结果产物
- Vue 前端通过同源 Flask API 获取结果目录，再读取受限 JSON/Markdown 产物，详细说明见
  [docs/frontend_handoff.md](docs/frontend_handoff.md)。

## 当前状态

- 已完成两组真实事件的端到端诊断闭环与 baseline 固化。
- 已完成阶段二 mock benchmark v1：
  - 总计 `38` 个 case
  - `clean = 20`
  - `noise = 10`
  - `compound = 8`
- 当前一级根因类别固定为 `5` 类：
  - `host_shutdown_or_poweroff`
  - `host_network_partition_or_isolation`
  - `service_process_failure`
  - `storage_or_disk_failure`
  - `config_or_env_misconfig`
- 已完成：
  - `E0` 真实基线回归
  - `E1` clean mock 准确率实验
- 已具备：
  - clean 组 LLM mock 生成
  - 并行云 API 调用
  - 事件级 Markdown 报告
  - Mermaid 拓扑/传播图渲染
- 说明：仓库中的部分 `experiments/output/stage2/` 目录保留了历史运行结果；当前有效 benchmark、类别定义与实验入口以 `data/mock/specs/` 和 `experiments/configs/*.json` 为准。
- 后续重点：
  - `E2` 上下文管理消融
  - `E3` 云模型 / 本地小模型成本对比
  - `E4` 稳定性实验
  - `E5` 鲁棒性实验
  - `E6` 拓扑增强实验（规划中）

## 仓库结构

```text
LLM_NetworkDiag/
├── AGENTS.md                            # 项目级 agent 工作约束
├── README.md                            # 项目说明与常用命令
├── data/
│   ├── raw/
│   │   └── dbsLogs/                     # 两组真实故障日志
│   ├── processed/
│   │   ├── dbsLogs_nul_cleaned/         # 去 NUL 后日志
│   │   ├── dbsLogs_nul_report.csv       # NUL 扫描报告
│   │   ├── dbsLogs_nul_cleaned_verify.csv
│   │   ├── dbsLogs_summary.txt
│   │   └── dbsLogs_parsed_sample/
│   └── mock/
│       ├── specs/                       # mock 场景规格
│       ├── service-inputs/              # mock service-input 树
│       ├── prompts/                     # clean 组 LLM 生成 prompt 包
│       ├── few-shot/                    # LLM mock 生成 few-shot 示例
│       ├── clean_llm_generation_report.json
│       ├── clean_llm_retry_report.json
│       ├── clean-llm-debug/             # LLM mock 生成失败响应落盘
│       └── validation_report.json       # mock 校验报告
├── diagnosis/
│   ├── feature_extractor.py             # 特征提取
│   ├── evidence_retriever.py            # evidence 检索
│   ├── llm_summarizer.py                # 服务级 digest 调用封装
│   ├── device_analyzer.py               # 主机级分析逻辑
│   ├── event_diagnoser.py               # 事件级诊断逻辑
│   ├── fault_taxonomy.py                # 根因 taxonomy 与归一化
│   ├── openai_config.py                 # 云 / 本地 OpenAI-compatible 配置读取
│   ├── parallel_utils.py                # 并发 worker 工具
│   ├── stage2_support.py                # stage2 benchmark / config / mock 支撑逻辑
│   └── schema/
│       ├── log_record.schema.json       # 统一日志 schema
│       └── log_parse_patterns.json      # 日志解析 pattern
├── scripts/
│   ├── clean_nul_bytes.py               # 清理日志中的 NUL 字节
│   ├── summarize_dbsLogs.py             # 抽样查看原始日志
│   ├── parse_dbslogs.py                 # 单 event 解析
│   ├── extract_features.py              # 单 event 特征抽取
│   ├── build_llm_inputs.py              # 构建 service-input
│   ├── run_llm_summary.py               # 服务级 digest
│   ├── run_device_analysis.py           # 主机级分析
│   ├── run_event_diagnosis.py           # 事件级诊断 + Markdown
│   ├── setup_stage2_assets.py           # 生成 baseline / mock / configs
│   ├── generate_clean_mock_with_llm.py  # 用 LLM 生成 clean mock
│   ├── validate_mock_dataset.py         # 校验 mock benchmark
│   ├── run_experiment_suite.py          # 按配置批量运行实验
│   ├── render_fault_graph.py            # 渲染 Mermaid 传播图
│   └── clean_outputs.py                 # 清理历史产物
├── experiments/
│   ├── baselines/
│   │   └── real_baseline.json           # 真实事件 baseline 与人工标签
│   ├── configs/
│   │   ├── e0_real_baseline.json
│   │   ├── e1_clean_mock.json
│   │   ├── e2_context_ablation.json
│   │   ├── e3_model_cost_compare.json
│   │   ├── e4_stability.json
│   │   └── e5_robustness.json
│   └── output/
│       ├── parse/
│       ├── feature-extract/
│       ├── input-build/
│       ├── digest/
│       ├── device-analysis/
│       ├── event-diagnosis/
│       └── stage2/                      # E0 / E1 等实验输出
├── docs/
│   ├── frontend_handoff.md              # 前端交付说明
│   ├── notes/
│   │   ├── plan.md                      # 阶段计划与实施记录
│   │   ├── log_schema_spec.md           # 日志字段设计
│   │   ├── LLM日志论文要点.md
│   │   └── 问题记录.md
│   ├── paper/                           # 参考论文与笔记
│   ├── reports/                         # 开题报告等材料
│   └── QwenDocs/                        # 本地 Qwen 接口兼容说明
├── tests/
│   ├── test_event_diagnoser.py
│   ├── test_event_markdown.py
│   ├── test_fault_taxonomy.py
│   ├── test_parallel_utils.py
│   └── test_stage2_support.py
├── pyproject.toml                       # Python 项目配置
├── uv.lock                              # uv 锁文件
└── requirements.txt                     # 由 uv.lock 导出的 pip 依赖列表（当前以 uv 为主）
```

## 快速开始

### 1. 安装依赖
需要先检查是否安装uv，安装后再执行以下代码

```bash
uv sync 
```

### 2. 配置环境变量

```bash
cp .env.example .env
```

然后编辑 `.env`，至少填写：

```bash
DEEPSEEK_API_KEY=your API key
```

如果要做本地 OpenAI-compatible 小模型对比，还可以配置：

```bash
QWEN_4BIT_OPENAI_BASE_URL=http://127.0.0.1:8001/v1
QWEN_8BIT_OPENAI_BASE_URL=http://127.0.0.1:8002/v1
```

### 3. 运行测试

```bash
UV_CACHE_DIR=/tmp/uv-cache uv run python -m unittest discover -s tests -p 'test_*.py'
```
Windows上使用以下(pycharm中在README中直接运行时如果代码前丢失$,可以将以下代码直接粘贴到到运行框回车）
```bash
$env:UV_CACHE_DIR="C:\tmp\uv-cache"; uv run python -m unittest discover -s tests -p 'test_*.py'
```

## 核心命令

下面的命令都可以直接在仓库根目录执行。以下命令为linux的bash格式，在windows的powershell使用时需注意格式。

### 1. 原始日志预处理

去 NUL：

```bash
uv run python scripts/clean_nul_bytes.py --copy-unchanged
```

抽样查看原始日志首部：

```bash
uv run python scripts/summarize_dbsLogs.py
```

### 2. 单事件主链路

单 event 解析：

```bash
uv run python scripts/parse_dbslogs.py \
  --event-dir data/processed/dbsLogs_nul_cleaned/20260128_135949_shutdown13host \
  --report experiments/output/parse/reports/dbsLogs_parse_report.20260128_135949_shutdown13host.json \
  --dst-root experiments/output/parse/parsed
```

单 event 特征抽取：

```bash
uv run python scripts/extract_features.py \
  --event-dir experiments/output/parse/parsed/20260128_135949_shutdown13host \
  --report experiments/output/feature-extract/reports/dbsLogs_features_report.20260128_135949_shutdown13host.json
```

构建 LLM 输入包：

```bash
uv run python scripts/build_llm_inputs.py \
  --parsed-event-dir experiments/output/parse/parsed/20260128_135949_shutdown13host \
  --features-report experiments/output/feature-extract/reports/dbsLogs_features_report.20260128_135949_shutdown13host.json \
  --output-dir experiments/output/input-build
```

服务级 digest：

```bash
uv run python scripts/run_llm_summary.py \
  --input-dir experiments/output/input-build/20260128_135949_shutdown13host \
  --output-dir experiments/output/digest \
  --limit-files 0 \
  --workers 4
```

说明：脚本会实时打印每个文件的 digest 完成进度；`--workers` 可按配额和限流情况调整。

主机级分析：

```bash
uv run python scripts/run_device_analysis.py \
  --digest-dir experiments/output/digest/20260128_135949_shutdown13host \
  --output-dir experiments/output/device-analysis \
  --workers 3
```

事件级诊断：

```bash
uv run python scripts/run_event_diagnosis.py \
  --device-analysis-dir experiments/output/device-analysis/20260128_135949_shutdown13host \
  --output-dir experiments/output/event-diagnosis
```

生成的 `event_diagnosis.md` 会包含：

- 最终诊断结论
- 故障传播过程
- 证据引用
- Mermaid 拓扑 / 传播图

### 3. 清理历史输出

实际清理：

```bash
uv run python scripts/clean_outputs.py
```

仅预览：

```bash
uv run python scripts/clean_outputs.py --dry-run
```

### 4. 打包前端交付代码

默认会按白名单打包，只包含代码、配置和前端交付说明，不包含 `.env`、原始日志、mock 数据、实验输出、论文和开题报告：

```bash
uv run python scripts/package_frontend_bundle.py
```

仅预览打包内容：

```bash
uv run python scripts/package_frontend_bundle.py --dry-run
```

如果前端需要联调数据、完整实验结果和 BiAn 相关材料，可使用扩展审阅包：

```bash
uv run python scripts/package_frontend_bundle.py --profile frontend_review
```

该 profile 会额外包含：

- `data/raw/`
- `data/processed/`
- `data/mock/`
- `experiments/`
- `docs/notes/` 中除 `问题记录.md` 外的内容
- `docs/paper/` 中与 BiAn 相关的 `sigcomm25-bian.{pdf,txt}` 与 `sigcomm25-bian-summary.md`

仍然不会包含：

- `.env` 和 `.env.*`
- `docs/reports/`
- `docs/QwenDocs/`
- `docs/notes/问题记录.md`
- `docs/paper/` 中其他与 BiAn 无关的论文

## 阶段二命令

*阶段二主要为实验测试目的服务，前端开发可以不关注*

### 1. 初始化阶段二资产

```bash
uv run python scripts/setup_stage2_assets.py
```

该脚本会生成：

- `experiments/baselines/real_baseline.json`
- `data/mock/specs/`
- `data/mock/service-inputs/`
- `data/mock/prompts/`
- `data/mock/few-shot/examples.json`
- `experiments/configs/e0_real_baseline.json`
- `experiments/configs/e1_clean_mock.json`
- `experiments/configs/e2_context_ablation.json`
- `experiments/configs/e3_model_cost_compare.json`
- `experiments/configs/e4_stability.json`
- `experiments/configs/e5_robustness.json`

### 2. 校验 mock benchmark

```bash
uv run python scripts/validate_mock_dataset.py
```

### 3. 用 LLM 生成 clean 组 mock

```bash
uv run python scripts/generate_clean_mock_with_llm.py \
  --workers 4 \
  --max-attempts 3 \
  --force
```

该脚本会实时打印每个 clean case 的请求、重试和完成进度；调试信息会写到 `data/mock/clean-llm-debug/`。

### 4. dry-run 一个实验配置

```bash
uv run python scripts/run_experiment_suite.py \
  --config experiments/configs/e1_clean_mock.json \
  --digest-workers 4 \
  --device-workers 3 \
  --dry-run
```

### 5. 运行 E0 真实基线

```bash
uv run python scripts/run_experiment_suite.py \
  --config experiments/configs/e0_real_baseline.json \
  --digest-workers 4 \
  --device-workers 3
```

### 6. 运行 E1 clean mock

```bash
uv run python scripts/run_experiment_suite.py \
  --config experiments/configs/e1_clean_mock.json \
  --digest-workers 4 \
  --device-workers 3
```

说明：运行器会实时转发 digest / device / event 各阶段日志，便于观察当前跑到哪个 case、host 或文件。

### 7. 渲染传播骨架图

```bash
uv run python scripts/render_fault_graph.py \
  --manifest data/mock/service-inputs/clean_host_network_partition_or_isolation_01/manifest.json \
  --output experiments/output/stage2/sample_fault_graph.md
```

## 结果查看

### 真实 baseline

- 配置：
  [experiments/configs/e0_real_baseline.json](/home/altria/workspace/LLM_NetworkDiag/experiments/configs/e0_real_baseline.json)
- 输出目录：
  [experiments/output/stage2/E0](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E0)

### clean mock

- 配置：
  [experiments/configs/e1_clean_mock.json](/home/altria/workspace/LLM_NetworkDiag/experiments/configs/e1_clean_mock.json)
- 输出目录：
  [experiments/output/stage2/E1](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E1)

### 典型结果文件

- 事件级 JSON：
  [event_diagnosis.json](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E0/20260128_135949_shutdown13host__deepseek_chat__full_context__r01/event-diagnosis/20260128_135949_shutdown13host/event_diagnosis.json)
- 事件级 Markdown：
  [event_diagnosis.md](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E0/20260128_135949_shutdown13host__deepseek_chat__full_context__r01/event-diagnosis/20260128_135949_shutdown13host/event_diagnosis.md)
- 主机级分析：
  [device_analysis.json](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E0/20260128_135949_shutdown13host__deepseek_chat__full_context__r01/device-analysis/20260128_135949_shutdown13host/10.0.3.13/device_analysis.json)
- 实验汇总：
  [suite_summary.md](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E1/suite_summary.md)

## 相关文档

- 阶段计划与实施记录：
  [docs/notes/plan.md](/home/altria/workspace/LLM_NetworkDiag/docs/notes/plan.md)
- 前端交付说明：
  [docs/frontend_handoff.md](/home/altria/workspace/LLM_NetworkDiag/docs/frontend_handoff.md)
- BiAn 论文总结：
  [docs/paper/sigcomm25-bian-summary.md](/home/altria/workspace/LLM_NetworkDiag/docs/paper/sigcomm25-bian-summary.md)
