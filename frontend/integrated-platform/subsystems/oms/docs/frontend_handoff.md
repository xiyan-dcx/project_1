# Frontend Handoff

本说明面向前端设计/实现同学，约定当前仓库可直接交付的结果文件、稳定字段，以及推荐的页面组织方式。

## 1. 当前交付方式

- 本副本使用 Vue 前端 + 同源 Flask HTTP API。数据仍是诊断链路生成的 JSON/Markdown 产物，但前端不扫描目录 HTML，也不猜测历史文件绝对路径。
- `GET /api/events` 返回普通结果与 stage2 结果目录，使用 `record_id` 区分同名事件的不同运行。页面直接使用返回的 `diagnosis_url`、`report_url` 和 `hosts[].analysis_url`。
- 前端可显式启动普通事件诊断；批量诊断会调用模型并覆盖对应普通产物，须确认。实验结果只读，不通过普通事件接口执行写操作。

### HTTP 约定

`GET /api/events` 返回 `{status, events, warnings}`。单条结果包含：

```ts
interface EventRecord {
  record_id: string
  event_id: string
  source: 'real' | 'mock' | 'unknown'
  suite: string | null
  run_id: string | null
  generated_at: string
  primary_failed_host: string
  root_cause_category: string
  confidence: string
  overall_severity: string
  summary: string
  diagnosis_url: string
  report_url: string | null
  hosts: { host_ip: string; analysis_url: string }[]
  capabilities: { delete: boolean; diagnose: boolean; scheduling: boolean }
}
```

| 接口 | 用途 |
|---|---|
| `GET /api/config` | 返回允许的模型配置字段，不包含无关环境变量 |
| `POST /api/config` | 保存显式提供的字段，空字符串表示清空，保留无关配置 |
| `POST /api/scan-new-logs` | 扫描固定 `data/raw/dbsLogs`，返回 `new_events` 和 `total_events` |
| `POST /api/run-diagnosis` | `{event_ids: string[]}`，返回 `task_id` |
| `GET /api/tasks` | 内存任务字典，用于刷新页面后重新跟踪运行任务 |
| `GET /api/task/:taskId` | 任务状态、进度与消息，前端每两秒轮询，无并行重复轮询 |
| `DELETE /api/event/:eventId` | 删除普通事件产物，不删除原始日志或实验结果 |
| `DELETE /api/events` | 清空普通流水线产物；运行中任务冲突时拒绝 |
| `POST /api/scheduling-advice` | `{event_id}`，返回建议与 token 用量，不执行调度 |

任务停止接口不提供虚假成功；真实子进程取消不在本次范围。关闭进度面板只收起 UI。资源缺失返回真实 404，只有已知 Vue 页面支持 History 回退。后端默认仅监听本机且无用户鉴权，不应直接暴露公网。

### 人工验收清单

- 普通结果和实验批次分别显示，同事件不同批次不串数据；详情刷新和直接路由访问正常。
- 诊断摘要、传播、拓扑、原始 Markdown 报告、主机分析均可查看，缺失字段显示明确空态。
- 快速切换事件/主机时旧请求不覆盖新内容；拓扑不虚构节点或物理连接。
- 筛选、CSV、临时数据的删除/清空、日志扫描及模拟任务的失败/完成反馈正常。
- 设置来自后端，重置只改草稿，保存才生效；浏览器 localStorage 中没有密钥。
- 页面切换和进度收起不停止任务轮询；后端重启后缺失任务有提示。
- 诊断和调度建议的真实调用仅由用户配置模型后手动验收，不能自动消耗 API 额度。
- 桌面和窄屏均符合黑白极简规范，键盘焦点明确；缺失资源、`.env`、源码等不可通过开发或构建服务访问。

自动化命令及网络阻塞状态见根目录 README。下文保留底层产物字段说明，不代表这些路径均能绕过 API 白名单直接公开。

## 2. 是否可以直接开始前端开发

- 可以。
- 当前结果文件已经足够支撑一个可用前端原型：
  - 事件列表页
  - 事件详情页
  - 主机级详情面板
  - Markdown 诊断报告展示
  - Mermaid 拓扑/传播图展示
- 但请不要直接依赖深层实验目录命名规则或内部推理中间字段；前端应只消费本文固定的文件和字段。

## 3. 推荐前端页面结构

### 3.1 事件列表页

- 展示每个 event / case 的：
  - `event_id`
  - 事件来源：`real` 或 `mock`
  - `generated_at`
  - `primary_failed_host`
  - `root_cause_category`
  - `confidence`
  - `overall_severity`

### 3.2 事件详情页

- 主体使用 `event_diagnosis.json` + `event_diagnosis.md`
- 推荐展示区块：
  - 最终诊断摘要
  - 主故障主机
  - 根因类别
  - 传播过程
  - 根因候选
  - Mermaid 拓扑/传播图
  - 证据引用

### 3.3 主机详情侧栏或抽屉

- 使用 `device_analysis.json`
- 推荐展示区块：
  - `overall_risk`
  - `device_summary`
  - `cross_service_findings`
  - `service_assessments`

## 4. 固定文件接口

前端应只依赖以下 4 类文件：

### 4.1 事件级最终结果

- 路径模式：
  - `experiments/output/event-diagnosis/<event_id>/event_diagnosis.json`
  - `experiments/output/stage2/<suite>/<run_id>/event-diagnosis/<event_id>/event_diagnosis.json`
- 用途：
  - 事件详情页的主数据源

### 4.2 事件级可直接展示的 Markdown

- 路径模式：
  - `experiments/output/event-diagnosis/<event_id>/event_diagnosis.md`
  - `experiments/output/stage2/<suite>/<run_id>/event-diagnosis/<event_id>/event_diagnosis.md`
- 用途：
  - 直接渲染人类可读诊断报告

### 4.3 主机级详情结果

- 路径模式：
  - `experiments/output/device-analysis/<event_id>/<host_ip>/device_analysis.json`
  - `experiments/output/stage2/<suite>/<run_id>/device-analysis/<event_id>/<host_ip>/device_analysis.json`
- 用途：
  - 主机下钻详情

### 4.4 运行报告

- 路径模式：
  - `experiments/output/event-diagnosis/<event_id>/run_report.json`
  - `experiments/output/stage2/<suite>/<run_id>/event-diagnosis/<event_id>/run_report.json`
- 用途：
  - 展示模型、生成时间、token 用量、输出文件路径等运行信息

## 5. 事件级 JSON 稳定字段

前端应优先依赖以下字段：

### 5.1 顶层字段

- `generated_at`
- `host_count`
- `input_context`
- `host_analyses`
- `llm`

### 5.2 事件诊断主体

位于：

- `llm.llm_output.event_diagnosis`

前端可稳定依赖：

- `executive_summary`
- `overall_severity`
- `primary_failed_host`
- `fault_propagation`
- `suspected_root_causes`
- `final_diagnosis`

### 5.3 最终诊断字段

位于：

- `llm.llm_output.event_diagnosis.final_diagnosis`

前端可稳定依赖：

- `statement`
- `root_cause_category`
- `confidence`
- `differential_rationale`

### 5.4 传播过程字段

位于：

- `llm.llm_output.event_diagnosis.fault_propagation[]`

前端可稳定依赖：

- `stage`
- `description`
- `evidence_refs`

### 5.5 根因候选字段

位于：

- `llm.llm_output.event_diagnosis.suspected_root_causes[]`

前端可稳定依赖：

- `cause`
- `confidence`
- `impacted_hosts`
- `impacted_services`
- `evidence_refs`

## 6. 主机级 JSON 稳定字段

位于：

- `llm.llm_output.device_analysis`

前端可稳定依赖：

- `host_ip`
- `overall_risk`
- `confidence`
- `device_summary`
- `cross_service_findings`
- `service_assessments`

## 7. 拓扑相关约定

- 如果 `event_diagnosis.json.input_context.topology.edges` 存在，则表示该事件具备显式拓扑信息。
- 如果该字段不存在或为空，则页面上应明确说明：
  - 当前图仅表示“推断传播”，不表示真实拓扑。
- `event_diagnosis.md` 已经内置了该说明；如果前端自行渲染图，也应保留同样语义。

## 8. 前端不应依赖的内容

以下内容属于内部实现细节，后续可能变化，不建议前端直接绑定：

- `host_temporal_features`
- `rule_candidates`
- `background_noise_candidates`
- 深层实验目录中的模型名、context variant、repeat 编码规则
- stage2 benchmark 的 case 命名规则本身

这些字段可以用于调试页，但不应作为页面主逻辑的强依赖。

## 9. 推荐的最小事件卡片视图

建议至少展示：

- `event_id`
- `generated_at`
- `primary_failed_host`
- `root_cause_category`
- `confidence`
- `overall_severity`
- `executive_summary`

## 10. 推荐的详情页数据读取顺序

1. 先读 `event_diagnosis.json`
2. 再读 `event_diagnosis.md`
3. 使用目录接口 `hosts[].analysis_url` 读取同一运行的 `device_analysis.json`，不直接跟随历史绝对路径
4. 如需展示运行成本，再读 `run_report.json`

## 11. 示例路径

### 11.1 真实事件

- 事件级 JSON：
  [event_diagnosis.json](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E0/20260128_135949_shutdown13host__deepseek_chat__full_context__r01/event-diagnosis/20260128_135949_shutdown13host/event_diagnosis.json)
- 事件级 Markdown：
  [event_diagnosis.md](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E0/20260128_135949_shutdown13host__deepseek_chat__full_context__r01/event-diagnosis/20260128_135949_shutdown13host/event_diagnosis.md)
- 主机级 JSON：
  [device_analysis.json](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E0/20260128_135949_shutdown13host__deepseek_chat__full_context__r01/device-analysis/20260128_135949_shutdown13host/10.0.3.13/device_analysis.json)

### 11.2 Mock 事件

- 事件级 JSON：
  [event_diagnosis.json](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E1/clean_config_or_env_misconfig_01__deepseek_chat__full_context__r01/event-diagnosis/clean_config_or_env_misconfig_01/event_diagnosis.json)
- 事件级 Markdown：
  [event_diagnosis.md](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E1/clean_config_or_env_misconfig_01__deepseek_chat__full_context__r01/event-diagnosis/clean_config_or_env_misconfig_01/event_diagnosis.md)
- 主机级 JSON：
  [device_analysis.json](/home/altria/workspace/LLM_NetworkDiag/experiments/output/stage2/E1/clean_config_or_env_misconfig_01__deepseek_chat__full_context__r01/device-analysis/clean_config_or_env_misconfig_01/10.0.3.13/device_analysis.json)

## 12. 在线 API 边界

本副本已提供第 1 节列出的同源 `/api` 接口。任务仅为单进程内存状态，不提供持久队列、真实取消或实验批次运行功能。分页、鉴权和跨系统平台接入不属于本次迁移范围。
