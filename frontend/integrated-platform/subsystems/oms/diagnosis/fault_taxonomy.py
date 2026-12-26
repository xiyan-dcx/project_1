from __future__ import annotations

import re
from typing import Final

FAULT_CATEGORIES: Final[tuple[str, ...]] = (
    "host_shutdown_or_poweroff",
    "host_network_partition_or_isolation",
    "service_process_failure",
    "storage_or_disk_failure",
    "config_or_env_misconfig",
)

LEGACY_FAULT_CATEGORY_ALIASES: Final[dict[str, str]] = {
    "host_network_or_service_unreachable": "host_network_partition_or_isolation",
}

FAULT_CATEGORY_DESCRIPTIONS: Final[dict[str, str]] = {
    "host_shutdown_or_poweroff": (
        "主机级关机、掉电、主动下线或整机失联；常见特征是其他主机集中报告该主机不可达，"
        "而该主机自身几乎没有持续性的对外失败提及，或出现 shutdown / poweroff / SIGTERM 等信号。"
    ),
    "host_network_partition_or_isolation": (
        "主机仍在线，但与集群其他主机发生断网、网络隔离或链路分区；常见特征是该主机同时存在"
        "入站与出站通信失败，并能解释跨主机传播。"
    ),
    "service_process_failure": (
        "关键服务进程崩溃、退出、启动失败或反复重启；故障主体是服务进程本身，而不是整机网络或配置。"
    ),
    "storage_or_disk_failure": (
        "磁盘、块设备、文件系统、挂载或 archive 初始化相关故障，是传播链的首要原因。"
    ),
    "config_or_env_misconfig": (
        "配置文件、license、环境变量、模板或集群配置不一致导致的初始化失败或行为异常。"
    ),
}

FAULT_CATEGORY_PATTERNS: Final[dict[str, tuple[re.Pattern[str], ...]]] = {
    "config_or_env_misconfig": (
        re.compile(r"配置|config|cluster\.yaml|cluster\.name", re.IGNORECASE),
        re.compile(r"license|licen[cs]e", re.IGNORECASE),
        re.compile(r"environment|env", re.IGNORECASE),
        re.compile(r"checksum.*mismatch|配置校验|模板", re.IGNORECASE),
        re.compile(r"cannot load .*conf|missing .*conf|No such file or directory", re.IGNORECASE),
    ),
    "storage_or_disk_failure": (
        re.compile(r"磁盘|存储|盘符|挂载|文件系统|归档", re.IGNORECASE),
        re.compile(r"disk|nvme|mount|archive|filesystem|serial", re.IGNORECASE),
        re.compile(r"/dev/[a-z]+", re.IGNORECASE),
    ),
    "service_process_failure": (
        re.compile(r"进程|崩溃|退出|重启|拉起失败|启动失败", re.IGNORECASE),
        re.compile(r"process|crash|exit|restart|OOM|service start", re.IGNORECASE),
    ),
    "host_shutdown_or_poweroff": (
        re.compile(r"关机|掉电|断电|下电|整机失联|主机失联", re.IGNORECASE),
        re.compile(r"shutdown|power[\s_-]*off|shutting down|SIGTERM|going down", re.IGNORECASE),
    ),
    "host_network_partition_or_isolation": (
        re.compile(r"断网|网络隔离|网络分区|链路中断|通信失败", re.IGNORECASE),
        re.compile(r"partition|isolation|network is unreachable", re.IGNORECASE),
        re.compile(r"connection timed out|connection reset|connection refused", re.IGNORECASE),
        re.compile(r"channelInactive|reachable changed", re.IGNORECASE),
    ),
}

IPV4_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"
)


def extract_ipv4_addresses(text: str) -> list[str]:
    if not text:
        return []

    seen: set[str] = set()
    ordered: list[str] = []
    for ip in IPV4_PATTERN.findall(text):
        if ip in seen:
            continue
        seen.add(ip)
        ordered.append(ip)
    return ordered


def is_allowed_fault_category(value: str) -> bool:
    return value in FAULT_CATEGORIES


def build_fault_taxonomy_prompt_text() -> str:
    lines = [
        "根因类别只允许从以下 6 个预定义标签中择一输出，禁止自造类别，禁止输出旧版泛化标签：",
    ]
    for category in FAULT_CATEGORIES:
        lines.append(f"- {category}: {FAULT_CATEGORY_DESCRIPTIONS[category]}")
    lines.append(
        "如果输入里同时存在多个异常，仍必须选择最能解释首发故障点和传播链的那一个主因类别；"
        "不要输出 host_network_or_service_unreachable、mixed_or_unknown 或其他自定义标签。"
    )
    return " ".join(lines)


def normalize_fault_category(
    raw_category: str,
    *,
    statement: str = "",
    differential_rationale: str = "",
    executive_summary: str = "",
    adopted_rule_candidates: list[str] | None = None,
    fallback_category: str = "",
) -> str:
    raw = str(raw_category or "").strip()
    legacy_fallback = ""
    if raw in LEGACY_FAULT_CATEGORY_ALIASES:
        legacy_fallback = LEGACY_FAULT_CATEGORY_ALIASES[raw]
        raw = ""
    if is_allowed_fault_category(raw):
        return raw

    adopted_text = " ".join(str(item or "") for item in (adopted_rule_candidates or []))
    merged_text = " ".join(
        part for part in [statement, differential_rationale, executive_summary, adopted_text] if part
    )

    for category in (
        "config_or_env_misconfig",
        "storage_or_disk_failure",
        "service_process_failure",
        "host_shutdown_or_poweroff",
        "host_network_partition_or_isolation",
    ):
        patterns = FAULT_CATEGORY_PATTERNS.get(category, ())
        if any(pattern.search(merged_text) for pattern in patterns):
            return category

    fallback = str(fallback_category or "").strip()
    if fallback in LEGACY_FAULT_CATEGORY_ALIASES:
        fallback = LEGACY_FAULT_CATEGORY_ALIASES[fallback]
    if is_allowed_fault_category(fallback):
        return fallback

    if is_allowed_fault_category(legacy_fallback):
        return legacy_fallback

    return ""
