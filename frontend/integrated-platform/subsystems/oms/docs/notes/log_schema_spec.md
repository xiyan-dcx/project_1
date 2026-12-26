# Day1：统一日志字段规范（可执行版）

本文档是第一周 Day1 的交付物，用于统一后续 `解析 → 摘要 → 诊断` 的输入格式。

## 1. 目标与范围
- 目标：定义跨服务统一日志记录结构，作为 Day2 解析器输出标准。
- 输入范围：`data/raw/dbsLogs` 下两组事件。
- 当前覆盖日志格式：
  - Java 风格：`WARN [2026-01-28 13:42:05,249][thread]logger(line):message`
  - Python 风格：`INFO [2026-01-28 13:42:07,477] [MainThread] [module] [file.py:func:35]: message`
  - Spring/Tomcat 风格：`WARN [2026-Jan-28 13:57:54.943][thread][class][108]:message`

## 2. 统一字段定义（v1）

| 字段 | 类型 | 必填 | 说明 | 示例 |
|---|---|---|---|---|
| event_id | string | 是 | 事件目录名，如 `20260128_135949_shutdown13host` | `20260128_135949_shutdown13host` |
| host_ip | string | 是 | 主机目录IP | `10.0.3.12` |
| service | string | 是 | 服务目录名 | `pengyun-datanode` |
| log_file | string | 是 | 日志文件名 | `datanode.log` |
| line_no | integer | 是 | 在该文件中的行号（从1开始） | `15` |
| format_type | string | 是 | 解析命中的格式类型：`java_like`/`python_like`/`spring_like`/`unknown` | `java_like` |
| timestamp | string\|null | 否 | 原始时间戳统一到 ISO 8601（UTC 未知时不补 `Z`） | `2026-01-28T13:42:05.249` |
| level | string\|null | 否 | 日志级别，统一为大写 | `WARN` |
| thread | string\|null | 否 | 线程名 | `udp-timeout-handler1` |
| module | string\|null | 否 | 模块/类名（不含行号） | `or$a` |
| module_line | integer\|null | 否 | 模块括号行号（若有） | `180` |
| message | string | 是 | 日志消息主文本（去除前缀结构） | `host [172.16.1.13] reachable changed from true to false, round cost 0` |
| raw_line | string | 是 | 原始文本行（不改动） | 原始整行 |
| parse_ok | boolean | 是 | 是否成功解析结构前缀 | `true` |
| parse_error | string\|null | 否 | 失败原因（仅 `parse_ok=false` 时填写） | `timestamp_unmatched` |

## 3. 解析规范
1. 时间戳规范化
   - `2026-01-28 13:42:05,249` → `2026-01-28T13:42:05.249`
   - `2026-Jan-28 13:57:54.943` → `2026-01-28T13:57:54.943`
2. 级别规范化：`debug/info/warn/error` 全部转大写。
3. 无法解析时：
   - `parse_ok=false`
   - `format_type=unknown`
   - `message=raw_line`
   - `parse_error` 记录失败类型。
4. 多行堆栈（如 Java stack trace）
   - 非首行按 `unknown` 记录；后续可在 Day2 增加“续行归并”策略。

## 4. 样例映射（来自现有数据）

### 4.1 Java 风格
**原始行**
`WARN [2026-01-28 13:42:05,249][udp-timeout-handler1]or$a(180):host [172.16.1.13] reachable changed from true to false, round cost 0`

**映射结果（核心字段）**
- format_type: `java_like`
- timestamp: `2026-01-28T13:42:05.249`
- level: `WARN`
- thread: `udp-timeout-handler1`
- module: `or$a`
- module_line: `180`
- message: `host [172.16.1.13] reachable changed from true to false, round cost 0`

### 4.2 Python 风格
**原始行**
`INFO [2026-01-28 13:42:07,477] [MainThread] [utils.logging_config] [logging_config.py:<module>:35]: Init logger by config:[/var/testing/packages/pengyun-datanode/config/python_logging.conf]`

**映射结果（核心字段）**
- format_type: `python_like`
- timestamp: `2026-01-28T13:42:07.477`
- level: `INFO`
- thread: `MainThread`
- module: `utils.logging_config`
- module_line: `35`
- message: `Init logger by config:[/var/testing/packages/pengyun-datanode/config/python_logging.conf]`

### 4.3 Spring/Tomcat 风格
**原始行**
`WARN [2026-Jan-28 13:57:54.943][DIH client builder1][py.dih.client.worker.DIHClientBuildWorker][108]:get dih instances form dih, endPoint: 10.0.3.12:10000 ...`

**映射结果（核心字段）**
- format_type: `spring_like`
- timestamp: `2026-01-28T13:57:54.943`
- level: `WARN`
- thread: `DIH client builder1`
- module: `py.dih.client.worker.DIHClientBuildWorker`
- module_line: `108`
- message: `get dih instances form dih, endPoint: 10.0.3.12:10000 ...`

## 5. Day1 验收标准
- 文档验收：字段表完整，必填/选填定义清晰。
- 样例验收：至少 3 种格式样例映射通过人工复核。
- 工程验收：JSON Schema 可用于后续校验（见 `diagnosis/schema/log_record.schema.json`）。

## 6. Day2 输入约束
- Day2 解析器输出必须满足本文件的字段定义。
- Day2 需新增指标：`bad_line_count`、`total_line_count`、`parse_ok_rate`。
