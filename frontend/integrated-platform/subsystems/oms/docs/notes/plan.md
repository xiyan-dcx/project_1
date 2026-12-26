## Plan: 阶段一成果总结与阶段二实验计划

本项目当前已经跑通从日志解析到事件级诊断的 MVP 闭环。阶段二不再扩展新的诊断链路，而是围绕 mock 数据集扩展、系统化实验评测、论文材料沉淀三件事推进，目标是把工程原型补齐为“有 benchmark、有实验矩阵、有结果汇总”的毕设级工作。

## 第一部分：阶段一成果摘要

### 1. 当前系统边界

- 当前主线已完成：`parse -> feature -> input-build -> digest -> device-analysis -> event-diagnosis`
- 当前真实数据范围固定为两组事件：
  - `20260128_135949_shutdown13host`
  - `20260128_145731_shutdown12network`
- 当前输出产物已覆盖：
  - 服务级 `*.digest.json`
  - 主机级 `device_analysis.json`
  - 事件级 `event_diagnosis.json` 与 `event_diagnosis.md`

### 2. 阶段一固定 baseline

- 两组真实事件共 `2` 个 event、`69` 个 `*.input.json` 包、`269135` 条结构化记录。
- 当前真实基线已固化为 `experiments/baselines/real_baseline.json`，后续所有实验都以它作为 sanity check。
- 当前 pipeline token 总量约 `464827`：
  - `20260128_135949_shutdown13host`: `228853`
  - `20260128_145731_shutdown12network`: `235974`
- 当前真实事件的回归基线包含两套标签：
  - `expected_regression`: 当前 pipeline 现状，用于回归测试。
  - `manual_ground_truth`: 人工语义标签，用于论文分析。

### 3. 已完成能力

- 已完成统一日志字段规范与机读 Schema。
- 已完成日志解析器、续行归并、特征抽取与 evidence 检索。
- 已完成服务级 digest、主机级 device analysis、事件级 diagnosis 三层推理。
- 已完成事件级规则增强：背景噪声识别、方向性特征、候选根因类别回填。
- 已完成事件诊断 Markdown 渲染，方便直接写实验记录与论文案例分析。

### 4. 当前限制

- 真实数据仅有两组，无法支撑正式实验矩阵。
- 当前仓库没有独立知识库，因此“RAG 对比”统一解释为 `evidence retrieval / context management` 消融。
- 本地小模型能力仍依赖 OpenAI-compatible server，不直接内置模型加载逻辑。

## 第二部分：阶段二计划

### 1. 阶段二目标

- 构建可控 mock benchmark，补齐数据规模与故障覆盖。
- 实现统一实验运行器，批量驱动 `digest -> device -> event` 三阶段。
- 正式评测性能、成本、稳定性、抗干扰与复合故障表现。
- 同步沉淀可直接写进论文的表格、Markdown 小结和案例图。

### 2. 阶段二接口与目录

#### 2.1 Baseline

- `experiments/baselines/real_baseline.json`
  - 固定字段：
    - `event_id`
    - `input_dir`
    - `digest_dir`
    - `device_analysis_dir`
    - `event_diagnosis_dir`
    - `feature_report`
    - `packet_count`
    - `structured_record_count`
    - `current_pipeline_result`
    - `manual_ground_truth`
    - `expected_regression`
    - `token_usage`

#### 2.2 Mock 数据

- `data/mock/specs/<case_id>.json`
  - 固定字段：
    - `case_id`
    - `topology_template`
    - `fault_category`
    - `primary_failed_host`
    - `secondary_faults`
    - `noise_profile`
    - `difficulty`
    - `expected_root_cause_category`
    - `expected_impacted_hosts`
    - `expected_impacted_services`
- `data/mock/service-inputs/<case_id>/manifest.json`
  - 固定字段：
    - `case_id`
    - `source=mock`
    - `scenario_summary`
    - `labels`
    - `noise_tags`
    - `topology`
    - `acceptance_checks`
    - `packet_files`
- `data/mock/service-inputs/<case_id>/<host>/<service>/<log>.input.json`
  - 沿用当前 `build_llm_inputs.py` 的 packet 结构，可直接喂给 `run_llm_summary.py`
- `data/mock/few-shot/examples.json`
  - 保存真实样例抽样结果，作为 mock 生成 few-shot 参考
- `data/mock/prompts/<case_id>.json`
  - 保存单 case 的 LLM 生成 prompt 包与目标 schema

#### 2.3 实验配置

- `experiments/configs/<suite>.json`
  - 当前已生成：
    - `e0_real_baseline.json`
    - `e1_clean_mock.json`
    - `e2_context_ablation.json`
    - `e3_model_cost_compare.json`
    - `e4_stability.json`
    - `e5_robustness.json`
  - 固定字段：
    - `suite_id`
    - `datasets`
    - `model_variants`
    - `context_variants`
    - `repeat_count`
    - `metrics`
    - `output_dir`

### 3. Mock benchmark v1

#### 3.1 数量与切分

- 总 case 数固定为 `38`
- `clean`: `20`
- `noise`: `10`
- `compound`: `8`

#### 3.2 故障类别

- `host_shutdown_or_poweroff`
- `host_network_partition_or_isolation`
- `service_process_failure`
- `storage_or_disk_failure`
- `config_or_env_misconfig`

#### 3.3 当前实现策略

- mock 生成粒度固定为“服务输入包”，不生成原始日志。
- 当前仓库已提供两层能力：
  - `noise` / `compound` 仍使用模板化 mock 数据生成结果
  - `clean` 可通过 `data/mock/prompts/` + `scripts/generate_clean_mock_with_llm.py` 覆盖为真实 LLM 生成
- 这样可以先保持复杂场景的稳定 benchmark，再逐步把 clean 基线切到 LLM 生成数据。

### 4. 工作包拆分

#### WP1. 固化真实 baseline

- 维护 `experiments/baselines/real_baseline.json`
- 固定记录两组真实事件的输入路径、特征报告、最终诊断、token 用量和人工标签
- 后续每次调 prompt 或模型，都先回归两组真实事件

#### WP2. Mock 数据集扩展

- 维护 `data/mock/specs/`
- 维护 `data/mock/service-inputs/`
- 维护 `data/mock/few-shot/` 与 `data/mock/prompts/`
- 每个 case 必须具备：
  - 明确主故障主机
  - 明确根因类别
  - 明确受影响主机/服务
  - 明确噪声标签或次要故障

#### WP3. Mock 校验器

- 入口脚本：`scripts/validate_mock_dataset.py`
- 校验项固定为：
  - JSON 结构合法
  - manifest / spec 一致
  - `packet_files` 可追溯
  - host/service 名称属于允许集合
  - `evidence.source_file` 与 packet 自洽
  - ground truth 不自相矛盾
  - 噪声标签不覆盖主故障

#### WP4. 实验运行器

- 入口脚本：`scripts/run_experiment_suite.py`
- 统一驱动：
  - `run_llm_summary.py`
  - `run_device_analysis.py`
  - `run_event_diagnosis.py`
- 每轮实验保存：
  - 命令 plan
  - 三阶段耗时
  - token 统计
  - 显存占用（best-effort）
  - 评分结果
  - 汇总 JSON / Markdown

#### WP5. 拓扑与传播图

- 入口脚本：`scripts/render_fault_graph.py`
- 基于 manifest 或 `event_diagnosis.json` 输出 Mermaid 骨架图
- 当前只做解释性增强，不纳入主评测指标

### 5. 正式实验矩阵

#### E0. 真实基线回归

- 配置：`experiments/configs/e0_real_baseline.json`
- 目标：
  - 回归两组真实事件

#### E1. clean mock 准确率

- 配置：`experiments/configs/e1_clean_mock.json`
- 目标：
  - 统计 clean mock 的首发主机命中率与根因类别准确率

#### E2. 上下文管理消融

- 配置：`experiments/configs/e2_context_ablation.json`
- 变体固定为：
  - `full_context`
  - `reduced_evidence`
  - `no_feature_summary`
  - `random_evidence_replace`

#### E3. 模型成本对比

- 配置：`experiments/configs/e3_model_cost_compare.json`
- 模型固定为：
  - `deepseek-chat`
  - `Qwen2.5-7B-Instruct` 4-bit
  - `Qwen2.5-7B-Instruct` 8-bit
- 当前默认通过环境变量接本地 OpenAI-compatible server

#### E4. 稳定性实验

- 配置：`experiments/configs/e4_stability.json`
- 同一输入重复 `5` 次
- 指标固定为：
  - `primary_failed_host_consistency`
  - `root_cause_category_consistency`
  - `evidence_ref_overlap`

#### E5. 鲁棒性实验

- 配置：`experiments/configs/e5_robustness.json`
- 评测对象固定为 `noise + compound`
- 重点检查：
  - 主因是否被噪声覆盖
  - 复合故障场景是否仍能锁定 primary root cause

#### E6. 拓扑增强实验

- 当前先作为规划项，后续单独落地配置与实现
- 目标：
  - 评估将集群拓扑信息作为事件级辅助先验或重排序信号后的收益
  - 使用更复杂的 mock 拓扑场景检验故障传播解释能力
- 计划对比：
  - 原始事件级诊断链路
  - topology-aware rerank / prompt injection 的增强链路
- 候选指标：
  - `primary_failed_host_accuracy`
  - `root_cause_category_accuracy`
  - `impacted_host_set_accuracy`
  - 复杂拓扑案例下的传播过程解释质量

### 6. 阶段验收标准

- `real_baseline` 已固化，且实验运行器能在 dry-run 下正确展开矩阵。
- `38` 个 mock case 全部通过校验，切分计数为 `20/10/8`。
- `E1-E5` 配置文件已生成，字段可直接供运行器消费；`E6` 作为后续拓扑增强实验预留。
- 实验输出目录统一落在 `experiments/output/stage2/` 下，且包含 `run_plan.json`、`suite_summary.json`、`suite_summary.md`。

### 7. 当前执行优先级

1. 先跑 `E0` 和 `E1`，分别确认真实回归与 clean mock 基线。
2. 再跑 `E2` 和 `E4`，把上下文消融与稳定性结果补齐。
3. 再跑 `E5`，沉淀鲁棒性案例。
4. 最后在单卡 GPU 条件下跑 `E3` 的 4-bit/8-bit 对比。
5. 预留 `E6` 作为拓扑增强专项实验。
6. 只有 `E1-E5` 跑通后，才考虑轻量 LoRA 作为加分项。

## 当前命令

1. 生成阶段二资产

```bash
uv run python scripts/setup_stage2_assets.py
```

2. 校验 mock benchmark

```bash
uv run python scripts/validate_mock_dataset.py
```

3. 用 LLM 生成 clean 组 mock 数据

```bash
uv run python scripts/generate_clean_mock_with_llm.py \
  --workers 4 \
  --max-attempts 3 \
  --force
```

4. dry-run 一个实验配置

```bash
uv run python scripts/run_experiment_suite.py \
  --config experiments/configs/e1_clean_mock.json \
  --dry-run
```

5. 渲染传播骨架图

```bash
uv run python scripts/render_fault_graph.py \
  --manifest data/mock/service-inputs/clean_host_network_partition_or_isolation_01/manifest.json \
  --output experiments/output/stage2/sample_fault_graph.md
```

## 实施记录

- [x] 已完成统一日志字段规范、机读 Schema 与解析 pattern 配置
- [x] 已完成日志解析器、续行归并、特征抽取与 evidence 检索
- [x] 已完成单 event 的 `digest -> device-analysis -> event-diagnosis` 闭环
- [x] 已完成事件级背景噪声识别、规则候选泛化与 Markdown 诊断渲染
- [x] 已固化真实 baseline：`experiments/baselines/real_baseline.json`
- [x] 已生成 mock benchmark v1：`38` 个 case，目录位于 `data/mock/specs` 与 `data/mock/service-inputs`
- [x] 已生成 mock few-shot 样例与 prompt 包：`data/mock/few-shot`、`data/mock/prompts`
- [x] 已完成 mock 校验器：`scripts/validate_mock_dataset.py`
- [x] 已完成实验运行器：`scripts/run_experiment_suite.py`
- [x] 已完成实验配置：`experiments/configs/e0-e5`
- [x] 已完成传播骨架图脚本：`scripts/render_fault_graph.py`
- [x] 已完成事件级 taxonomy 收敛与规则回归修复：去除过时类别 `host_network_or_service_unreachable`，统一为 5 类预定义故障标签
- [x] 已修复中文场景下 IP 提取失败导致的 rule candidate 失真问题，并补充 `tests/test_fault_taxonomy.py`、`tests/test_event_diagnoser.py` 回归测试
- [x] 已完成真实事件 `20260128_135949_shutdown13host` 的定向复查；最新产物位于 `experiments/output/recheck-v4/event-diagnosis/20260128_135949_shutdown13host/`，当前结果已回归到 `primary_failed_host=10.0.3.13`、`root_cause_category=host_shutdown_or_poweroff`
- [x] 已从 `feature-extract` 重新串联真实事件输入后重跑 `E1`；真实基线两条事件均已回归正确，并已同步修正 `experiments/baselines/real_baseline.json` 与 `experiments/output/stage2/E1/suite_summary.{json,md}` 中旧 baseline 导致的误判统计
- [x] 已移除 `heartbeat_or_registration_failure` 一级根因类别；stage2 mock benchmark、实验配置与校验逻辑已同步收敛到 5 类 taxonomy
- [x] 已完成云 API 调用并行化改造：`run_llm_summary.py` 与 `run_device_analysis.py` 支持 `--workers` 并发调用，`run_experiment_suite.py` 支持 `--digest-workers` / `--device-workers` 且会实时转发子阶段日志
- [x] 已将真实回归从 `E1` 拆分为独立 `E0`，并新增 `scripts/generate_clean_mock_with_llm.py` 用于把 clean 组 mock 覆盖为真实 LLM 生成版本
- [x] 已完善 clean LLM mock 生成脚本：支持坏 JSON 自动重试、失败原始响应落盘、失败尝试 token 统计；当前 clean 组 `20/20` case 已成功生成并通过 `scripts/validate_mock_dataset.py` 校验
- [x] 已将 `E6` 拓扑增强实验加入后续规划，并增强 `event_diagnosis.md` 输出：加入故障传播过程、证据引用和 Mermaid 拓扑/传播图
- [x] 已增强 `event_diagnosis.md` 中 Mermaid 图样式：主故障节点高亮、次故障与受影响节点分层显示、拓扑边与传播边视觉区分，并在无拓扑 manifest 时明确标注“仅展示推断传播”
- [x] 已修复增强版 Mermaid 图在 Typora 等旧版渲染器中的兼容性问题：移除不兼容的 `init` 指令与 `linkStyle color` 写法，收敛为更保守的样式语法
- [x] 已补充前端交付说明：新增 `docs/frontend_handoff.md`，固定当前文件级交付方式、推荐页面结构与前端应依赖的稳定字段，并在 `README.md` 中加入入口
- [x] 已重整 `README.md`：按当前仓库状态更新目录结构、快速开始、单事件主链路命令、阶段二实验命令与结果查看说明，并移除过时文件名和旧实验描述
- [x] 已新增安全导出脚本 `scripts/package_frontend_bundle.py`：默认按白名单打包前端可接收的代码、配置与交付文档，排除 `.env`、数据目录、实验输出、论文和开题报告；`README.md` 已补充对应命令
- [x] 已扩展 `scripts/package_frontend_bundle.py` 支持 `--profile frontend_review`：可按前端联调需求额外打包 `data/raw/`、`data/processed/`、`data/mock/`、完整 `experiments/`、`docs/notes/` 中除 `问题记录.md` 外内容，以及 BiAn 相关论文材料；`README.md` 已同步补充说明

## OMS Vue 迁移实施记录（2026-09-17）

- 已建立 `/home/gaoruiyang/OMS-vue` 独立副本，原 OMS 未修改。复制业务文件 1,998 个、约 2.13 GiB；排除密钥配置、旧虚拟环境、缓存和软链接，文件哈希及隔离审计位于 `docs/isolation-audit/`。
- 已按子系统根目录 + `src/` 结构建立 Vue 3 + TypeScript 工程，不设置 `frontend/`；提供 Router、Pinia、Element Plus、Lucide、Mermaid 的依赖声明，以及根目录 `system_config.ts`。
- 已实现黑白灰主题、响应式导航、全局任务进度、事件列表筛选、CSV 导出、日志扫描与批量诊断交互。任务轮询在页面切换和面板收起时继续运行。
- 已实现诊断五个分区、同运行主机分析、原始 Markdown 报告与调度建议；拓扑区分实线输入连接、虚线推断关联和首要故障标记，不虚构节点或全连接图。
- 已实现模型设置、后端配置回填、显式保存与草稿重置；密钥不进入浏览器持久存储。
- 已适配结果目录、Vue 静态服务和路径边界，配置修改保留无关字段；修复 queued 任务轮询，以及开发服务对必需 Element Plus 样式的放行。
- 已通过 36 项 Python 单元测试（使用系统 Python，不依赖原 OMS 环境）；实际目录读取 33 条结果、98 份主机分析，164 个返回资源 URL 全部响应 200。模型调用与子进程在测试中使用模拟，不运行真实诊断。
- 已复核原目录 4,871 个文件：内容变化 0、新增 0。复核命令为 `python3 -B scripts/verify_original_unchanged.py`。
- 外网依赖安装暂时受阻：npm、PyPI 直连及现有代理连接失败，不能据此宣称最新稳定版本已解析、前端构建已通过。保留 `latest` 安装意图，联网后需生成锁文件并检查版本兼容性。
- 按用户补充指示，已清除执行环境中的大小写代理变量及 npm proxy/https-proxy 配置，并将用户 npm registry 设为 npmmirror、pip index-url 设为清华镜像；重新请求仍连接超时，阿里云备用 PyPI 镜像也不通。未关闭 TLS 校验或改动防火墙。
- 类型检查、lint、Vitest、生产构建与浏览器验收仍未完成，原因是依赖不可用；验证待办保留进行中，不能标记全部交付完成。详见 `docs/migration-verification.md`。

### 前端安装后检查修复（2026-09-17）

- 用户通过 SSH 反向代理安装前端依赖后，已修复 lint 的 11 个错误与 17 个警告：TypeScript SFC 符号检查交给 vue-tsc，控制字符检查改为等价字符串判断，移除无用初始赋值并整理模板。Mermaid 仅对严格模式生成的受控 SVG 插入点作局部规则豁免。
- 为 Vite 配置添加显式 `.ts` 导入及对应 TypeScript 选项，native config loader 提示已消除。
- 重新执行 `npm run typecheck`、`npm run lint`、`npm test`、`npm run build` 全部通过；4 个测试文件共 34 项通过，产物生成于 `dist/`。
- 前文“前端依赖不可用”的状态已被本次结果替代；浏览器验收、Lucide 弃用迁移与依赖漏洞审计仍未完成，未将整体迁移标记为全部验收通过。

### 页面端口调整（2026-09-17）

- 按用户要求，Vite 开发页面和 serve_all.py 构建页面入口均改为 3000，两种模式二选一。独立 api_server.py 默认保留 5001，开发代理保持对应，避免自代理或端口冲突。
- 同步 npm dev 命令、Vite、Playwright 配置与启动文档；浏览器测试不复用可能属于原 OMS 的 3000 服务。保留回环监听与 OMS_PORT 覆盖，未停止或启动任何原服务。
- 类型检查、lint 与 36 项 Python 回归测试通过；本次未启动长期运行服务。此前缺少 Flask 的环境问题仍需完成依赖安装，不能靠修改端口解决。

### 模型设置表格优化（2026-10-11）

- 已阅读开发规范、README、AGENTS 与前端交付说明；本次只调整 OMS-vue 的模型设置前端，保持黑白灰、集中主题、根目录 + src/ 结构，不修改原 OMS 或真实模型配置。
- `src/views/SettingsView.vue` 将原来逐服务展开的长表单合并为模型表格，展示选用项、服务、Base URL、模型名称与密钥填写状态；表格利用可用横向空间，窄屏在表格区域内滚动。连接限制与凭据说明默认折叠。
- 新增 `src/components/ModelSettingsDialog.vue`：按行编辑、密码输入、地址校验，弹窗使用独立副本；取消不会影响页面草稿，“应用到草稿”不会提交后端。页面仍以“保存配置”显式写入，保存失败保留草稿并允许重试。
- `src/stores/settings.ts` 集中模型字段映射，连接检查可指定任意配置行，不改变当前选用模型；保留 Bearer、无凭据 URL、禁止重定向、10 秒超时及取消后的旧响应隔离。“放弃修改”恢复最近读取/保存的快照，“恢复默认”仍需确认并另行保存。
- 保持 `/api/config` 的扁平字段协议，真实支持范围仍为 3 个预设 + 1 个自定义配置位；没有添加不能持久化的前端模型记录。Qwen 预设的模型名称和 EMPTY 凭据固定，任意多模型增删需后续扩展后端与推理读取逻辑。
- 类型检查、lint、39 项 Vitest 回归测试与生产构建通过，更新产物位于 `dist/`；浏览器测试配置和新增用例的独立严格类型/lint 检查通过，Playwright 共发现桌面/手机 6 个用例。构建仍保留大分块警告，未通过修改阈值隐藏。
- 检测到 3000 已有 Python 服务，未停止或复用。为 Playwright 增加 `OMS_BROWSER_PORT`，实际使用 3100 尝试单项回归；因缺少 Chromium headless shell，执行在浏览器启动处失败，不能标记页面级验收通过。隔离测试服务已自动退出；README 已补充安装浏览器和独立端口命令，未安装新依赖、调用真实模型或运行真实诊断。

### 维护修复（2026-10-22）

- 项目建立 git 仓库，基线提交保存修复前的状态；`.gitignore` 去重，并排除 `data/processed/`（约 128 MB 派生数据）。
- 文档改为实际部署位置：p3-02（`10.166.33.36`），SSH 隧道地址同步更正。按用户要求保留默认监听 `0.0.0.0`，文档写明接口无鉴权、可用 `OMS_HOST=127.0.0.1` 限制；原 OMS 目录不在 p3-02，`verify_original_unchanged.py` 只能在存放原目录的机器上运行。
- `package.json` 依赖从 `latest` 固定为当前已安装版本的 `^` 范围，锁文件根条目同步；`requirements.txt` 由 `uv export` 生成。
- 诊断任务支持停止：`POST /api/task/<id>/stop` 终止当前阶段的整个进程组（含其派生的子进程），任务状态为 `stopped`，已完成阶段的产物保留；排队中的任务直接停止。进度面板新增“停止任务”按钮并需确认。
- 任务历史写入 `experiments/output/web-tasks.json`（保留最近 200 条，清空诊断结果不会删除）；服务重启后，重启前未完成的任务标记为失败。
- 监控大盘：根因知识库移至 `src/api/knowledge.ts`；无诊断数据时不再显示 6 台虚构的“正常运行”主机；修正“监听新日志”“秒级自动研判”等与实际不符的文案；移除未使用的定时器。
- 颜色集中到 `src/assets/theme.css` 的 `--oms-*` 变量，页面与组件样式中不再有字面色值（Mermaid 主题配置除外）。修复 5 个诊断组件引用 10 个未定义 CSS 变量（`--foreground`、`--rainflow-divider` 等）导致边框、底色和等宽字体失效的问题。
- 删除根目录遗留文件：`copy_副本.jpg`、旧版 `diagnosis_viewer.html`、`FRONTEND_HANDOFF_MANIFEST.txt`、占位 `main.py`（旧地址跳转保留）。
- 验证：类型检查、lint 通过，44 项 Vitest、40 项 Python 单元测试通过；另用真实子进程验证停止任务会同时结束阶段脚本派生的子进程。

### 监控大盘风险指数（2026-10-22）

- 背景：组会上蒋老师建议大盘增加面向非技术人员、可直接体现情况的风险指标。原“集群综合健康指数”统计全部 33 条记录（含 28 条实验/模拟记录）、无时间衰减、无处置状态，分数无法回升，已替换。
- 后端：事件记录新增 `occurred_at`（日志最后时间戳，缺失时用诊断时间并标记 `occurred_at_estimated`）、`impacted_hosts`（过滤 `unknown_host` 等占位）、`status`/`status_updated_at`/`resolved_at`；新增 `POST /api/event/<id>/status`，状态存于 `experiments/output/event-status.json`；删除或清空诊断产物时同步清除状态。实验记录状态为空且不可修改。
- 前端：`src/api/risk.ts` 实现单项风险、叠加指数、四档等级、主机风险和 7 天趋势；大盘新增风险指数卡片（趋势折线、与昨日对比、主要来源、分数构成）、主机风险等级方阵、处置状态与操作按钮，事件表改为显示处置状态与当前风险；默认只统计真实事件，可勾选包含实验数据。等级用图标、文字和边框线型区分，不依赖颜色。
- 当前数据：5 条真实事件均为“待处置”，指数 76（高）；10.0.3.12 为高风险（发源两次网络隔离，其中 `test_event` 与 `20260128_145731_shutdown12network` 为同一批日志）。已在浏览器验证：标记最高风险事件为已恢复后指数降至 66、趋势显示“较昨日 −10”，重新打开后恢复 76；测试产生的状态文件已删除。
- 验证：类型检查、lint 通过，54 项 Vitest（新增 10 项风险计算用例）、43 项 Python 单元测试通过；手机宽度无横向滚动。

### SnowAPI 设计系统（Rainflow 控制台皮肤）前端 UI 升级（2026-10-25）

- 令牌层与全局主题：新增 `src/assets/tokens.css` 并在 `src/assets/theme.css` 顶层引入，建立纯黑白 OKLCH 两极派生令牌（`--background` / `--foreground` + `color-mix()` 表面推导）、Rainflow 三级无边框表面（`--rainflow-surface`、`--rainflow-surface-strong`、`--rainflow-surface-inset` 与发丝分隔线 `--rainflow-divider`）、独立浮层令牌、圆角/密度/字体调节轴及暗色极性翻转令牌；保留 `--oms-*` 与 Element Plus `--el-*` 单一真源桥接。
- 排版、组件契约与无障碍：遵循标题字重上限 `500`、负字距微调与全局数据区 `tabular-nums` 等宽数字对齐；统一引入 `data-slot` / `data-variant` / `data-size` / `data-visual-region` 属性契约（墨色胶囊主按钮、无边框色阶面板、分段胶囊 Tabs、胶囊状态徽章）；所有状态过渡限定显式属性与 `150ms` `ease-out-cubic`，并提供完整 `prefers-reduced-motion: reduce` 兜底与移动端输入防缩放。
- 全页面升级：重构应用侧栏与顶栏骨架（`App.vue`、`TaskProgress.vue`、`NotFoundView.vue`）、监控大盘（消除多层嵌套边框，优化 `OverviewView.vue`、`RiskIndexCard.vue`、`HostRiskMatrix.vue`、`RiskLevelBadge.vue`）、诊断分析工作台（分段标签与五分区子组件 `DiagnosisView.vue`、`src/components/diagnosis/*.vue`）以及事件管理与系统设置表格弹窗（`EventsView.vue`、`SettingsView.vue`、`ModelSettingsDialog.vue`），所有组件遵循 `props.xxx` 非解构契约且页面与组件样式零硬编码 hex 色值。
- 验证：类型检查、ESLint、54 项前端 Vitest 单元测试、43 项后端 Python 单元测试及 Vite 生产构建（产物已更新至 `dist/`）全部通过，并通过无头 Firefox 桌面与移动端视口实测渲染验收。

### 品牌图标与 favicon（2026-10-25）

- 品牌标志由字母 O 改为几何“错位四象限”：圆分为四块、右上块向上错开，表示集群中一台主机被隔离或失联；单色无装饰，16px 下十字缝做了整像素对齐。
- 新增 `src/components/BrandMark.vue`（24 网格、`currentColor`），替换 `App.vue` 侧栏 `.brand-mark` 中的字母；新增 `public/favicon.svg`（随系统深色模式反色）、`public/favicon.ico`（16/32/48，黑底白标）与 `public/assets/apple-touch-icon.png`（180×180），在 `index.html` 引用。apple-touch-icon 放在 `assets/` 下以沿用 `serve_all.py` 已放行的静态路径，无需改后端；`vite.config.ts` 开发服务器白名单同步放行这三个图标。
- 验证：改动文件 ESLint 通过，类型检查与 Vite 生产构建通过（产物已更新至 `dist/`），前端 Vitest 通过；线上 `/favicon.svg`、`/favicon.ico`、`/assets/apple-touch-icon.png` 均返回 200。

### 风险指数规则修订与诊断准确率（2026-11-02）

- 背景：大盘风险指数长期显示 76（高），原因是同一故障被重复计分（`test_event` 与 `20260128_145731_shutdown12network`）、数月前的测试事件因 0.3 时效下限永不衰减，以及影响范围按单个事件的主机数计算、恒为满值。
- 规则（`src/api/risk.ts`）：根因与首发主机相同、发生时间相差 30 分钟内的诊断视为同一故障，只按最新一次计分；去掉 0.3 时效下限；超过 7 天仍未关闭的事件不计入指数，在风险卡片中单独提示“请确认是否已恢复”；影响范围改为受影响主机占全部监控主机的比例。事件表与通报中标明“超期未关闭”“重复诊断”。
- 准确率：新增 `GET /api/evaluation`（`web_support.evaluation_summary`），逐条统计 `experiments/output/stage2/*/suite_summary.json` 中带标准答案的评测结果；大盘“AI 故障研判引擎”卡片改为“AI 诊断准确率”，当前为根因 20/22（91%）、首发主机 22/22（100%），注明为离线评测。
- 当前数据：去重后 4 起真实事件均超过 7 天未关闭，指数为 0（低），卡片提示 4 起待确认。
- 验证：类型检查、ESLint 通过，59 项 Vitest（新增去重、超期、全集群范围与准确率用例）、44 项 Python 单元测试通过。需重新 `npm run build` 并重启 `serve_all.py` 后生效。

### 品牌色与语义色配色（2026-11-09）

- 审查：主题定义位于 `src/assets/tokens.css`，Element Plus 桥接位于 `src/assets/theme.css`；处置状态文案沿用 `src/api/labels.ts`，风险判定沿用 `src/api/risk.ts`（0–19 低、20–49 关注、50–79 高、80–100 严重）。没有修改计算、接口、去重、超期、趋势数据或等级阈值。
- 主题：品牌蓝用于主按钮、链接、Logo、侧栏选中项和指标标题图标；新增风险 tone/ink 与处置状态映射，所有颜色混合改用 Oklab。Element Plus 完整主色色阶覆盖含 hover/禁用态；已有 `.dark` 变量按暗色规范补齐，并修复默认 body 皮肤覆盖暗色表面的问题。
- 组件：新增 `StatusBadge.vue` 与仅供呈现使用的 `statusTones.ts`，风险徽章、大盘处置状态、引擎就绪/运行状态、任务状态及诊断页严重度/主机与服务风险标签共用圆点胶囊。置信度保持中性；原先借用 primary 表示深色标签/任务进度的地方改用 foreground，不让非交互信息变为品牌蓝。
- 大盘：四张指标卡增加 6% 品牌蓝渐变和 24px Lucide 图标底块；主机卡增加 4% 风险底色、等级边框、3px 分数条和标题颜色图例，保留页脚线型说明；风险指数增加 5px 分数条、等级文字色与真实趋势面积渐变/末点突出。重点通报“开始处置”为主按钮、“标记已恢复”为次按钮，事件表处置状态/当前风险沿用语义徽章，“排障详情”为品牌蓝。
- 保留现有布局、字号、间距及文案，包括当前版本的“AI 诊断准确率”和离线评测内容；仅新增任务要求的状态元素。严重主机卡使用可见的 3px double 边框，等量缩减内部 padding 保持外部几何尺寸。
- 验证：`npm run build`、`npm run lint`、59 项 Vitest、IDE diagnostics 与 `git diff --check` 通过；生产产物更新至 `dist/`。构建仅保留基线已有的超过 500 kB 分块警告，没有调高阈值掩盖。全项目旧混色空间搜索无残留。
- 浏览器：生产 `/overview` 明/暗色检查通过；真实数据仍为风险 0、4 起超期未关闭，未伪造为参考图的 76。另在浏览器内临时挂载现有组件验证 76 分、高/关注/低/严重边框、分数条和趋势样式，以及 Element Plus 弹窗、下拉选中态、分页、开关的主色；未修改后端状态，检查后恢复真实页面。移动端另作视口溢出检查。
- 已有环境问题：隔离 3100 开发页被开发服务器白名单拦截 `/node_modules/vite/dist/client/env.mjs` 而空白；未扩大本次配色范围修改 `vite.config.ts`，转用正常的生产构建页验收。临时开发服务已停止，原 3000 服务未重启或终止。

### 可切换深色主题（2026-11-09）

- 以本次深色规范替换旧灰黑 `.dark` 配色：`html.dark` 使用深蓝灰页面/侧栏/卡片/浮层，品牌色改为提亮青蓝，语义色和风险 ink 提亮。默认 Rainflow body 皮肤仅在 `html:not(.dark)` 生效，浅色原有品牌蓝、表面、混色和拓扑颜色保持不变。没有修改布局、字号、间距、业务文案、接口、风险阈值或趋势数据。
- `src/composables/useTheme.ts` 统一主题状态，默认跟随系统，手动选择写入 `localStorage.oms-theme`；无保存偏好时监听系统 change，跨标签 storage 变化同步主题。存储不可用时仍可切换。主题更新先同步 html class，再通过两帧 `theme-switching` 暂停过渡；HMR 清理监听。`index.html` 的首屏脚本位于所有样式之前，启动前应用保存/系统偏好。
- `App.vue` 顶部标题栏最右新增 32px 月亮/太阳按钮，中文 aria-label/title 随主题切换；全屏与所有路由共用主题。未添加可选的设置页外观表单，避免额外改布局；README 说明清除偏好恢复跟随系统的方法。
- `main.ts` 按主样式、Element Plus dark 变量、项目主题的顺序导入；`theme.css` 显式覆盖青蓝主色色阶及深蓝灰背景/文字/边框/fill 色阶，并对亮青按钮与分页选中项使用深色文字。下拉、日期面板、tooltip、Message、Notification、弹窗及表格随主题；仅浮层保留投影，选中 Tabs/主机控件的旧轻阴影在深色关闭。开发白名单仅增加必需的 dark/css-vars.css 路径，未扩展对业务文件的访问。
- 提取强度变量：`--badge-tint/line`、`--host-tint/line`、`--kpi-tint`、`--chip-tint/line/ink`、`--area-opacity`，浅色保留 13/35%、4/55%、6%、11/18%、0.16；深色改为 16/40%、9/55%、5%、14/25%、0.22。所有硬编码颜色令牌已审计，76 个字面色值变量均有暗色覆盖或主题别名覆盖，派生的 table/color/oms 别名继续自动跟随。
- 补充变量（规范外）：`--topology-node-fill/ink/line`、`--topology-primary-line`、`--topology-surface/line/secondary/tertiary`，浅色保留原 Mermaid 色值，深色分别引用 inset/foreground/muted-foreground/card/secondary；`--selection-shadow`、`--host-selection-shadow` 浅色保留原阴影、深色为 none；`--theme-color-scheme` 深色为 dark。规范中列出的其它基础/语义/图表/侧栏/浮层与 Element Plus 色阶均已覆盖，无遗漏字面色值。
- 图表：风险趋势为手写 SVG，直接跟随 CSS 变量；拓扑为 Mermaid SVG，新增 `cssColor.ts` 将实际 body 上的变量转为 sRGB RGBA（兼容浅色 body 皮肤），主题切换时重取配色并重新渲染，保留原渲染序号隔离。Mermaid classDef 不接受 CSS var，故生成源码只保留线宽/线型，节点色通过范围限定 CSS 覆盖，连接和标签走解析后的主题值；不改节点、连线或故障标注逻辑。
- 测试：新增 7 项主题/首屏初始化用例和 1 项真实 Mermaid 样式语法解析用例，共 67 项 Vitest 通过；类型检查、ESLint、IDE diagnostics、生产构建与 diff whitespace 检查通过。构建仅保留基线已有的超过 500 kB 分块警告。未新增依赖，`@vueuse/core` 仅作为 Element Plus 的已有间接依赖，不直接引用。
- 浏览器：已检查大盘、诊断摘要/拓扑/完整报告、事件管理、系统设置及 Qwen 编辑弹窗的深色，没有发现残留亮色表面；拓扑节点/连线/文字明暗切换即时生效，浅色恢复原颜色。用浏览器内临时控件检查 Element Plus 下拉、日期面板、分页、开关、tooltip、Message、Notification；临时控件已移除，无后端写入。手动切换及刷新保持、清除偏好后刷新跟随系统均验证，首屏脚本在 CSS 前执行；实时系统 change 由单元测试覆盖，内嵌浏览器的 CDP 外观模拟虽更新 matches 却不派发 change，不能据此宣称已完成真实操作系统外观切换实测。
- 390px 移动端深色大盘无横向溢出，切换按钮保持 32×32 且位于标题栏最右侧。最终构建产物已更新至 `dist/`，未启动或重启已有后端服务，浏览器已恢复真实大盘。

## 原有后续工作

- 基于阶段二资产的轻量 LoRA 微调，提升模型对事件诊断的适应性与稳定性
- 补一个复杂拓扑的实验，看看复杂网络下的诊断表现
- 联合打分与设备排序
- 原始日志级 mock 数据生成

### 首页返回入口发布
- 2026-11-09 22:22:18：侧栏底部新增返回首页，地址 http://10.166.33.36:5188/；工作副本构建和预览通过。发布前备份：/home/gaoruiyang/portal-integration/backups/oms-release-20261109-222050/before-release.tar.gz。正式页面待浏览器复核。
