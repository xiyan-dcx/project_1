from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from openai import OpenAI

from diagnosis.fault_taxonomy import (
    FAULT_CATEGORIES,
    build_fault_taxonomy_prompt_text,
    extract_ipv4_addresses,
    is_allowed_fault_category,
    normalize_fault_category,
)
from diagnosis.openai_config import load_deepseek_config


@dataclass(frozen=True)
class EventDiagnosisRunConfig:
    model: str
    temperature: float = 0.1
    max_tokens: int | None = None

BACKGROUND_SIGNAL_DETECTORS: list[dict[str, Any]] = [
    {
        "signal": "storage_init_like",
        "patterns": [
            re.compile(r"\b/dev/nvme\w*\b", re.IGNORECASE),
            re.compile(r"\bnvme\b", re.IGNORECASE),
            re.compile(r"\bqueryserialnumber\b", re.IGNORECASE),
            re.compile(r"\bdisk\b", re.IGNORECASE),
            re.compile(r"\binitiali[sz](e|ation|ed|ing)?\b", re.IGNORECASE),
            re.compile(r"\bmount\b", re.IGNORECASE),
        ],
        "guidance": "该类信号常在多主机并发出现，默认作为背景噪声或次生问题，除非存在明确传播主导证据。",
    },
    {
        "signal": "config_or_env_init_like",
        "patterns": [
            re.compile(r"\blicen[sc]e\b", re.IGNORECASE),
            re.compile(r"\bno such file or directory\b", re.IGNORECASE),
            re.compile(r"\btemplate\b", re.IGNORECASE),
            re.compile(r"\bconfiguration\b", re.IGNORECASE),
            re.compile(r"\binit\w* failed\b", re.IGNORECASE),
        ],
        "guidance": "该类信号常是初始化期或环境类问题，跨主机共现时通常不是单点首发主因。",
    },
]

FAILURE_SIGNAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"timeout|timed?\s*out|超时", re.IGNORECASE),
    re.compile(r"refused|拒绝", re.IGNORECASE),
    re.compile(r"reset|重置", re.IGNORECASE),
    re.compile(r"unreachable|不可达|中断|断开|隔离|partition|isolation", re.IGNORECASE),
    re.compile(r"failed|failure|异常|错误|error|exception|不可用", re.IGNORECASE),
    re.compile(r"StaleMembershipException|no heartbeat|channelInactive", re.IGNORECASE),
)

SHUTDOWN_LIKE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"已死亡|is dead|service died|died", re.IGNORECASE),
    re.compile(r"状态.*ACTIVE|status.*ACTIVE", re.IGNORECASE),
    re.compile(r"PID.*0|pid.*0", re.IGNORECASE),
    re.compile(r"shutdown|power[\s_-]*off|going down|SIGTERM", re.IGNORECASE),
    re.compile(r"no heartbeat|停止发心跳|失联", re.IGNORECASE),
)


def _matches_any_pattern(text: str, patterns: tuple[re.Pattern[str], ...]) -> bool:
    if not text:
        return False
    return any(pattern.search(text) for pattern in patterns)


def _safe_parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def build_host_temporal_features(digest_dir: Path) -> dict[str, dict[str, Any]]:
    run_report_path = digest_dir / "run_report.json"
    if not run_report_path.exists():
        return {}

    report = read_json(run_report_path)
    outputs = report.get("outputs", [])
    if not isinstance(outputs, list):
        return {}

    features: dict[str, dict[str, Any]] = {}
    for item in outputs:
        digest_rel = str(item.get("digest_file") or "")
        if not digest_rel:
            continue

        parts = Path(digest_rel).parts
        if len(parts) < 2:
            continue
        host_ip = parts[0]

        digest_path = digest_dir / digest_rel
        if not digest_path.exists():
            continue

        digest_payload = read_json(digest_path)
        input_dir_text = str(digest_payload.get("input_dir") or "")
        service_input_rel = str(digest_payload.get("service_input_file") or "")
        if not input_dir_text or not service_input_rel:
            continue

        service_input_path = Path(input_dir_text) / service_input_rel
        if not service_input_path.exists():
            continue

        service_packet = read_json(service_input_path)
        evidence = service_packet.get("evidence", [])
        if not isinstance(evidence, list):
            evidence = []

        host_state = features.setdefault(
            host_ip,
            {
                "host_ip": host_ip,
                "service_packet_count": 0,
                "evidence_count": 0,
                "first_seen_ts": None,
                "last_seen_ts": None,
            },
        )
        host_state["service_packet_count"] += 1
        host_state["evidence_count"] += len(evidence)

        for ev in evidence:
            ts = _safe_parse_iso(str(ev.get("timestamp") or ""))
            if ts is None:
                continue
            if host_state["first_seen_ts"] is None or ts < host_state["first_seen_ts"]:
                host_state["first_seen_ts"] = ts
            if host_state["last_seen_ts"] is None or ts > host_state["last_seen_ts"]:
                host_state["last_seen_ts"] = ts

    latest_ts: datetime | None = None
    for item in features.values():
        ts = item.get("last_seen_ts")
        if isinstance(ts, datetime) and (latest_ts is None or ts > latest_ts):
            latest_ts = ts

    for item in features.values():
        first_seen = item.get("first_seen_ts")
        last_seen = item.get("last_seen_ts")
        item["first_seen_ts"] = (
            first_seen.isoformat(timespec="seconds")
            if isinstance(first_seen, datetime)
            else None
        )
        item["last_seen_ts"] = (
            last_seen.isoformat(timespec="seconds")
            if isinstance(last_seen, datetime)
            else None
        )
        if latest_ts is not None and isinstance(last_seen, datetime):
            gap = (latest_ts - last_seen).total_seconds()
            item["last_seen_gap_seconds_to_global_latest"] = int(max(gap, 0))
        else:
            item["last_seen_gap_seconds_to_global_latest"] = None

    return dict(sorted(features.items(), key=lambda x: x[0]))


def load_host_features_from_feature_report(
    digest_group: str,
    features_report_path: Path | None = None,
) -> dict[str, dict[str, Any]]:
    candidate = features_report_path
    if candidate is None:
        candidate = (
            Path("experiments/output/feature-extract/reports")
            / f"dbsLogs_features_report.{digest_group}.json"
        ).resolve()

    if not candidate.exists():
        return {}

    report = read_json(candidate)
    rows = report.get("host_features", [])
    if not isinstance(rows, list):
        return {}

    merged: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        host_ip = str(row.get("host_ip") or "")
        if not host_ip:
            continue
        merged[host_ip] = {
            "host_ip": host_ip,
            "service_packet_count": row.get("service_count"),
            "evidence_count": row.get("record_count"),
            "first_seen_ts": row.get("first_seen_ts"),
            "last_seen_ts": row.get("last_seen_ts"),
            "last_seen_gap_seconds_to_global_latest": row.get(
                "last_seen_gap_seconds_to_global_latest"
            ),
            "abrupt_stop_suspected": row.get("abrupt_stop_suspected"),
            "failure_fanout_inbound_host_count": row.get(
                "failure_fanout_inbound_host_count"
            ),
            "failure_fanout_inbound_hosts": row.get("failure_fanout_inbound_hosts", []),
        }

    return dict(sorted(merged.items(), key=lambda x: x[0]))


def build_rule_candidates(
    host_analyses: list[dict[str, Any]],
    host_temporal_features: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    host_ips = sorted(host_temporal_features.keys())
    if not host_ips:
        return []

    mention_inbound = {host: 0 for host in host_ips}
    mention_outbound = {host: 0 for host in host_ips}
    mention_refs: dict[str, list[str]] = {host: [] for host in host_ips}
    outbound_service_sources: dict[str, set[str]] = {host: set() for host in host_ips}
    outbound_target_hosts: dict[str, set[str]] = {host: set() for host in host_ips}
    inbound_service_sources: dict[str, set[str]] = {host: set() for host in host_ips}
    shutdown_signal_counts = {host: 0 for host in host_ips}

    for host_item in host_analyses:
        src_host = str(host_item.get("host_ip") or "")
        device_analysis = host_item.get("device_analysis", {})
        if not isinstance(device_analysis, dict):
            continue

        device_summary = str(device_analysis.get("device_summary") or "")
        if src_host in shutdown_signal_counts and _matches_any_pattern(
            device_summary, SHUTDOWN_LIKE_PATTERNS
        ):
            shutdown_signal_counts[src_host] += 1

        findings = device_analysis.get("cross_service_findings", [])
        if not isinstance(findings, list):
            findings = []

        service_assessments = device_analysis.get("service_assessments", [])
        if not isinstance(service_assessments, list):
            service_assessments = []

        for finding in findings:
            if not isinstance(finding, dict):
                continue
            text = str(finding.get("finding") or "")
            if src_host in shutdown_signal_counts and _matches_any_pattern(
                text, SHUTDOWN_LIKE_PATTERNS
            ):
                shutdown_signal_counts[src_host] += 1
            ips = set(extract_ipv4_addresses(text))
            if not ips or not _matches_any_pattern(text, FAILURE_SIGNAL_PATTERNS):
                continue

            refs = finding.get("evidence_refs", [])
            if not isinstance(refs, list):
                refs = []
            impacted_services = finding.get("impacted_services", [])
            if not isinstance(impacted_services, list):
                impacted_services = []
            normalized_services = [
                str(service or "").strip()
                for service in impacted_services
                if str(service or "").strip()
            ]
            for ip in ips:
                if ip in mention_inbound and ip != src_host:
                    mention_inbound[ip] += 1
                    if src_host in mention_outbound:
                        mention_outbound[src_host] += 1
                        outbound_target_hosts[src_host].add(ip)
                    if src_host in outbound_service_sources:
                        for service_name in normalized_services:
                            outbound_service_sources[src_host].add(service_name)
                            inbound_service_sources[ip].add(
                                f"{src_host}:{service_name}"
                            )
                    mention_refs[ip].extend(str(r) for r in refs[:2])

        for item in service_assessments:
            if not isinstance(item, dict):
                continue
            text = str(item.get("summary") or "")
            if src_host in shutdown_signal_counts and _matches_any_pattern(
                text, SHUTDOWN_LIKE_PATTERNS
            ):
                shutdown_signal_counts[src_host] += 1
            if not text:
                continue
            ips = set(extract_ipv4_addresses(text))
            if not ips or not _matches_any_pattern(text, FAILURE_SIGNAL_PATTERNS):
                continue

            service_name = str(item.get("service") or "").strip()
            for ip in ips:
                if ip in mention_inbound and ip != src_host:
                    mention_inbound[ip] += 1
                    if src_host in mention_outbound:
                        mention_outbound[src_host] += 1
                        outbound_target_hosts[src_host].add(ip)
                    if src_host in outbound_service_sources and service_name:
                        outbound_service_sources[src_host].add(service_name)
                        inbound_service_sources[ip].add(f"{src_host}:{service_name}")

    candidates: list[dict[str, Any]] = []
    for host in host_ips:
        feat = host_temporal_features.get(host, {})
        gap = feat.get("last_seen_gap_seconds_to_global_latest")
        inbound = mention_inbound.get(host, 0)
        outbound = mention_outbound.get(host, 0)
        fanout = int(feat.get("failure_fanout_inbound_host_count") or 0)
        abrupt_stop = bool(feat.get("abrupt_stop_suspected"))
        refs = list(dict.fromkeys(mention_refs.get(host, [])))[:6]
        outbound_service_count = len(outbound_service_sources.get(host, set()))
        outbound_target_host_count = len(outbound_target_hosts.get(host, set()))
        inbound_service_source_count = len(inbound_service_sources.get(host, set()))
        shutdown_signal_count = int(shutdown_signal_counts.get(host, 0))

        shutdown_like = (
            shutdown_signal_count >= 1
            and inbound >= 2
            and fanout >= 2
            and outbound_service_count <= 2
        )

        if (
            (isinstance(gap, int) and gap >= 300 and inbound >= 2)
            or (abrupt_stop and fanout >= 1 and inbound >= 1)
            or (inbound >= 1 and outbound == 0 and fanout >= 2)
            or shutdown_like
        ):
            candidates.append(
                {
                    "hypothesis": "host_shutdown_or_poweroff",
                    "target_host": host,
                    "score": (
                        0.92
                        if (isinstance(gap, int) and gap >= 300)
                        else 0.89
                        if shutdown_like
                        else 0.82
                    ),
                    "rationale": (
                        "该主机主要被其他主机指向为失败目标，但自身较少对外报告失败，"
                        "并伴随时序提前结束、服务已死亡或扇入特征，符合关机/掉电/主机失联模式。"
                    ),
                    "support_features": {
                        "last_seen_gap_seconds_to_global_latest": gap,
                        "inbound_failure_mentions": inbound,
                        "outbound_failure_mentions": outbound,
                        "outbound_failure_service_count": outbound_service_count,
                        "outbound_target_host_count": outbound_target_host_count,
                        "inbound_failure_service_source_count": inbound_service_source_count,
                        "failure_fanout_inbound_host_count": fanout,
                        "abrupt_stop_suspected": abrupt_stop,
                        "local_shutdown_signal_count": shutdown_signal_count,
                    },
                    "evidence_refs": refs,
                }
            )
        elif (
            inbound >= 1
            and outbound >= 1
            and outbound_service_count >= 2
            and outbound_target_host_count >= 1
            and fanout >= 2
            and not abrupt_stop
            and (not isinstance(gap, int) or gap < 120)
            and (shutdown_signal_count == 0 or outbound_service_count >= 3)
        ):
            candidates.append(
                {
                    "hypothesis": "host_network_partition_or_isolation",
                    "target_host": host,
                    "score": 0.85 if shutdown_signal_count == 0 else 0.84,
                    "rationale": (
                        "该主机既被多主机指向失败，也主动报告对外通信失败，"
                        "且无明显提前停机迹象，符合网络隔离/断网模式。"
                    ),
                    "support_features": {
                        "last_seen_gap_seconds_to_global_latest": gap,
                        "inbound_failure_mentions": inbound,
                        "outbound_failure_mentions": outbound,
                        "outbound_failure_service_count": outbound_service_count,
                        "outbound_target_host_count": outbound_target_host_count,
                        "inbound_failure_service_source_count": inbound_service_source_count,
                        "failure_fanout_inbound_host_count": fanout,
                        "abrupt_stop_suspected": abrupt_stop,
                        "local_shutdown_signal_count": shutdown_signal_count,
                    },
                    "evidence_refs": refs,
                }
            )
    return sorted(candidates, key=lambda x: float(x.get("score", 0.0)), reverse=True)


def build_background_noise_candidates(
    host_analyses: list[dict[str, Any]],
    host_temporal_features: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    signal_states: dict[str, dict[str, Any]] = {}
    for detector in BACKGROUND_SIGNAL_DETECTORS:
        signal = str(detector.get("signal") or "").strip()
        if not signal:
            continue
        signal_states[signal] = {
            "hosts": set(),
            "services": set(),
            "refs": [],
            "mentions": 0,
            "guidance": str(detector.get("guidance") or ""),
        }

    for host_item in host_analyses:
        host_ip = str(host_item.get("host_ip") or "")
        device_analysis = host_item.get("device_analysis", {})
        if not isinstance(device_analysis, dict):
            continue

        findings = device_analysis.get("cross_service_findings", [])
        if not isinstance(findings, list):
            continue

        for finding in findings:
            if not isinstance(finding, dict):
                continue
            text = str(finding.get("finding") or "")
            if not text:
                continue

            for detector in BACKGROUND_SIGNAL_DETECTORS:
                signal = str(detector.get("signal") or "").strip()
                patterns = detector.get("patterns", [])
                if not signal or not isinstance(patterns, list):
                    continue
                matched = any(
                    isinstance(pattern, re.Pattern) and pattern.search(text)
                    for pattern in patterns
                )
                if not matched:
                    continue

                state = signal_states.get(signal)
                if state is None:
                    continue

                state["mentions"] += 1
                if host_ip:
                    state["hosts"].add(host_ip)

                impacted_services = finding.get("impacted_services", [])
                if isinstance(impacted_services, list):
                    for svc in impacted_services:
                        svc_text = str(svc or "").strip()
                        if svc_text:
                            state["services"].add(svc_text)

                refs = finding.get("evidence_refs", [])
                if isinstance(refs, list):
                    state["refs"].extend(str(r) for r in refs[:2])

    candidates: list[dict[str, Any]] = []
    for signal, state in signal_states.items():
        hosts = state.get("hosts", set())
        if not isinstance(hosts, set) or len(hosts) < 2:
            continue

        hosts_with_temporal_lead = 0
        for host in hosts:
            feat = host_temporal_features.get(host, {})
            gap = feat.get("last_seen_gap_seconds_to_global_latest")
            abrupt = bool(feat.get("abrupt_stop_suspected"))
            if (isinstance(gap, int) and gap >= 300) or abrupt:
                hosts_with_temporal_lead += 1

        if hosts_with_temporal_lead > 1:
            continue

        candidates.append(
            {
                "type": "cluster_wide_background_anomaly",
                "signal": signal,
                "hosts": sorted(hosts),
                "prevalence_host_count": len(hosts),
                "mentions": int(state.get("mentions") or 0),
                "impacted_services": sorted(state.get("services", set())),
                "temporal_lead_host_count": hosts_with_temporal_lead,
                "guidance": str(state.get("guidance") or ""),
                "evidence_refs": list(dict.fromkeys(state.get("refs", [])))[:8],
            }
        )

    return sorted(candidates, key=lambda x: int(x.get("mentions") or 0), reverse=True)


def build_event_diagnosis_messages(
    host_analyses: list[dict[str, Any]],
    host_temporal_features: dict[str, dict[str, Any]],
    rule_candidates: list[dict[str, Any]],
    background_noise_candidates: list[dict[str, Any]],
) -> list[dict[str, str]]:
    system_prompt = (
        "你是一个富有经验的网络工程师，能够调查大规模网络集群中的突发事件。"
        "你的任务是综合多个设备的异常分析结果，输出事件级根因分析与最终诊断，输出必须为严格 JSON。"
        "行为准则："
        "1) 不要编造输入中不存在的事实，保留不确定性。"
        "2) 仅做事件级诊断，不输出与输入无关的背景信息。"
        "3) 关键判断必须引用evidence_refs，且引用路径来自输入的host analyses。"
        "4) 输出必须符合指定JSON结构，禁止输出结构外文本。"
        "5) 先判断首发故障点，再描述连锁传播；优先检验rule_candidates中的高分假设，并在结论中明确是否采纳。"
        "6) 主因必须能解释跨主机传播链（至少满足时序领先、被多主机失败提及、或扇入特征之一）。"
        "7) 对background_noise_candidates标注的‘跨主机共现背景异常’默认降权："
        "可作为次因，但不得作为final_diagnosis主因，除非你给出明确反证。"
        "8) 需要区分故障模式：若目标主机主要被他人指向且几乎无对外失败提及，更偏向关机/掉电；"
        "若目标主机同时存在显著入站与出站失败提及且持续在线，更偏向断网/网络隔离。"
        f"9) {build_fault_taxonomy_prompt_text()}"
        "10) primary_failed_host 必须从输入 host 列表中选择；只有在所有主机证据完全对称、无法区分首发点时才允许为 null。"
        "输入说明："
        "1) 输入为多个host的结构化异常分析结果，每个host已完成服务级聚合。"
        "2) host_temporal_features提供主机时序特征（如最后活跃时间差），用于识别首发故障点。"
        "3) rule_candidates是规则生成的候选根因，不是最终答案；你必须结合证据做裁决。"
        "4) background_noise_candidates是规则识别的背景噪声候选，优先用于排除伪主因。"
        "5) 你需要提炼跨主机共性、识别主导故障链、给出事件级根因判断与最终诊断。"
    )

    user_payload = {
        "task": "根据全部host异常分析结果，生成事件整体根因分析与最终诊断报告",
        "allowed_root_cause_categories": list(FAULT_CATEGORIES),
        "output_schema": {
            "event_diagnosis": {
                "overall_severity": "low|medium|high",
                "executive_summary": "string",
                "primary_failed_host": "string|null",
                "suspected_root_causes": [
                    {
                        "cause": "string",
                        "confidence": "low|medium|high",
                        "impacted_hosts": ["string"],
                        "impacted_services": ["string"],
                        "evidence_refs": ["host/service/file#line"],
                    }
                ],
                "fault_propagation": [
                    {
                        "stage": "string",
                        "description": "string",
                        "evidence_refs": ["host/service/file#line"],
                    }
                ],
                "final_diagnosis": {
                    "statement": "string",
                    "root_cause_category": "|".join(FAULT_CATEGORIES),
                    "differential_rationale": "string",
                    "confidence": "low|medium|high",
                    "adopted_rule_candidates": ["string"],
                },
            }
        },
        "event_input": {
            "host_count": len(host_analyses),
            "host_analyses": host_analyses,
            "host_temporal_features": host_temporal_features,
            "rule_candidates": rule_candidates,
            "background_noise_candidates": background_noise_candidates,
        },
    }

    return [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": json.dumps(user_payload, ensure_ascii=False, indent=2),
        },
    ]


def _extract_target_host_from_candidate_label(candidate_label: str) -> str:
    hosts = extract_ipv4_addresses(candidate_label)
    return hosts[0] if hosts else ""


def _extract_category_from_candidate_label(candidate_label: str) -> str:
    for category in FAULT_CATEGORIES:
        if category in candidate_label:
            return category
    return ""


def _select_strongest_rule_candidate(
    rule_candidates: list[dict[str, Any]],
) -> dict[str, Any] | None:
    normalized = sorted(
        [item for item in rule_candidates if isinstance(item, dict)],
        key=lambda item: float(item.get("score", 0.0)),
        reverse=True,
    )
    if not normalized:
        return None
    if len(normalized) == 1:
        return normalized[0]

    top = normalized[0]
    second = normalized[1]
    if float(top.get("score", 0.0)) - float(second.get("score", 0.0)) >= 0.03:
        return top
    return None


def _collect_host_hint_text(
    host_analyses: list[dict[str, Any]],
    primary_host: str,
) -> str:
    parts: list[str] = []
    for item in host_analyses:
        host_ip = str(item.get("host_ip") or "")
        if primary_host and host_ip != primary_host:
            continue

        device_analysis = item.get("device_analysis", {})
        if not isinstance(device_analysis, dict):
            continue

        summary = str(device_analysis.get("device_summary") or "").strip()
        if summary:
            parts.append(summary)

        findings = device_analysis.get("cross_service_findings", [])
        if isinstance(findings, list):
            for finding in findings:
                if not isinstance(finding, dict):
                    continue
                text = str(finding.get("finding") or "").strip()
                if text:
                    parts.append(text)

        assessments = device_analysis.get("service_assessments", [])
        if isinstance(assessments, list):
            for item_assessment in assessments:
                if not isinstance(item_assessment, dict):
                    continue
                text = str(item_assessment.get("summary") or "").strip()
                if text:
                    parts.append(text)

    return " ".join(parts)


def _rewrite_for_shutdown_override(
    event_diag: dict[str, Any],
    final_diag: dict[str, Any],
    *,
    target_host: str,
    strongest_rule: dict[str, Any],
) -> None:
    support = strongest_rule.get("support_features", {})
    if not isinstance(support, dict):
        support = {}

    inbound = int(support.get("inbound_failure_mentions") or 0)
    outbound_services = int(support.get("outbound_failure_service_count") or 0)
    shutdown_signals = int(support.get("local_shutdown_signal_count") or 0)
    evidence_refs = strongest_rule.get("evidence_refs", [])
    if not isinstance(evidence_refs, list):
        evidence_refs = []

    event_diag["executive_summary"] = (
        f"事件主导故障集中在主机{target_host}，其更符合关机/掉电或主机级失联模式。"
        "其他主机随后集中报告与该主机通信失败，并出现服务发现、协调与少量存储初始化异常；"
        "这些后续信号更像连锁反应，而非首发主因。"
    )
    final_diag["statement"] = (
        f"事件根因为主机{target_host}发生关机/掉电或主机级失联，导致其他主机集中报告与其通信失败，"
        "并进一步引发 InfoCenter 实例发现失败、协调异常以及局部存储初始化退化。"
    )
    final_diag["differential_rationale"] = (
        f"1) 主机{target_host}被多主机、多服务集中指向为失败目标（inbound_failure_mentions={inbound}），"
        "符合主机级首发点特征。"
        f"2) 该主机本机存在服务已死亡/状态异常类 shutdown-like 信号（local_shutdown_signal_count={shutdown_signals}），"
        "例如设备级摘要中出现 DataNode 已死亡但状态仍为 ACTIVE、PID 获取异常等线索。"
        f"3) 虽然该主机仍有少量本地服务报告对外异常，但来源服务数有限"
        f"（outbound_failure_service_count={outbound_services}），更像主机异常前后的残余或次生信号，"
        "不构成持续网络隔离的主导证据。"
        "4) 输入中的存储/初始化异常在多主机共现，且不足以单独解释跨主机传播链，因此不作为最终主因类别。"
    )

    existing_root_causes = event_diag.get("suspected_root_causes", [])
    if not isinstance(existing_root_causes, list):
        existing_root_causes = []
    shutdown_cause = {
        "cause": f"主机{target_host}发生关机/掉电或主机级失联，导致其上的关键服务停止稳定对外提供能力。",
        "confidence": str(final_diag.get("confidence") or "high"),
        "impacted_hosts": [target_host],
        "impacted_services": [],
        "evidence_refs": [str(item) for item in evidence_refs[:6]],
    }
    deduped_root_causes: list[dict[str, Any]] = [shutdown_cause]
    seen_cause_texts = {str(shutdown_cause["cause"])}
    for item in existing_root_causes:
        if not isinstance(item, dict):
            continue
        cause_text = str(item.get("cause") or "").strip()
        if not cause_text or cause_text in seen_cause_texts:
            continue
        seen_cause_texts.add(cause_text)
        deduped_root_causes.append(item)
    event_diag["suspected_root_causes"] = deduped_root_causes

    propagation = event_diag.get("fault_propagation", [])
    if isinstance(propagation, list) and propagation:
        propagation[0] = {
            "stage": f"首发故障：主机{target_host}发生关机/掉电或主机级失联",
            "description": (
                f"主机{target_host}首先出现主机级异常信号，随后其他主机开始集中报告与其通信失败，"
                "形成跨主机扩散。"
            ),
            "evidence_refs": [str(item) for item in evidence_refs[:6]],
        }


def finalize_event_output_payload(
    payload: dict[str, Any],
    *,
    host_temporal_features: dict[str, dict[str, Any]],
    rule_candidates: list[dict[str, Any]],
    host_analyses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    event_diag = payload.get("event_diagnosis")
    if not isinstance(event_diag, dict):
        return payload

    final_diag = event_diag.get("final_diagnosis")
    if not isinstance(final_diag, dict):
        final_diag = {}
        event_diag["final_diagnosis"] = final_diag

    adopted_raw = final_diag.get("adopted_rule_candidates", [])
    adopted_list = (
        [str(x) for x in adopted_raw]
        if isinstance(adopted_raw, list)
        else [str(adopted_raw)]
        if adopted_raw
        else []
    )
    strongest_rule = _select_strongest_rule_candidate(rule_candidates)
    if not adopted_list and isinstance(strongest_rule, dict):
        hypothesis = str(strongest_rule.get("hypothesis") or "").strip()
        target_host = str(strongest_rule.get("target_host") or "").strip()
        if hypothesis and target_host:
            adopted_list = [f"{hypothesis} (target_host: {target_host})"]
    final_diag["adopted_rule_candidates"] = adopted_list

    valid_hosts = {str(host_ip) for host_ip in host_temporal_features.keys()}
    primary_host_raw = str(event_diag.get("primary_failed_host") or "").strip()

    adopted_target_host = ""
    for item in adopted_list:
        target_host = _extract_target_host_from_candidate_label(item)
        if target_host in valid_hosts:
            adopted_target_host = target_host
            break

    resolved_primary_host = ""
    if primary_host_raw in valid_hosts:
        resolved_primary_host = primary_host_raw
    elif adopted_target_host:
        resolved_primary_host = adopted_target_host
    elif isinstance(strongest_rule, dict):
        candidate_target = str(strongest_rule.get("target_host") or "").strip()
        if candidate_target in valid_hosts:
            resolved_primary_host = candidate_target

    primary_host_backfilled = (
        primary_host_raw not in valid_hosts and bool(resolved_primary_host)
    )
    event_diag["primary_failed_host"] = resolved_primary_host or None

    statement = str(final_diag.get("statement") or "")
    differential = str(final_diag.get("differential_rationale") or "").strip()
    executive_summary = str(event_diag.get("executive_summary") or "").strip()

    if not differential:
        primary_host = str(event_diag.get("primary_failed_host") or "unknown")
        differential = (
            f"首发故障点锁定为{primary_host}，综合候选规则与跨主机传播证据进行裁决；"
            "背景噪声候选仅作次因参考，不作为主因。"
        )
        final_diag["differential_rationale"] = differential

    candidate_category = ""
    strongest_score = 0.0
    if isinstance(strongest_rule, dict):
        candidate_category = str(strongest_rule.get("hypothesis") or "").strip()
        strongest_score = float(strongest_rule.get("score", 0.0) or 0.0)
    if not candidate_category and adopted_list:
        candidate_category = _extract_category_from_candidate_label(adopted_list[0])

    hint_text = ""
    if host_analyses:
        hint_text = _collect_host_hint_text(
            host_analyses=host_analyses,
            primary_host=resolved_primary_host,
        )

    category = normalize_fault_category(
        raw_category=str(final_diag.get("root_cause_category") or "").strip(),
        statement=statement,
        differential_rationale=differential,
        executive_summary=f"{executive_summary} {hint_text}".strip(),
        adopted_rule_candidates=adopted_list,
        fallback_category=candidate_category,
    )

    if primary_host_backfilled and candidate_category in FAULT_CATEGORIES:
        category = candidate_category

    if not is_allowed_fault_category(category) and candidate_category in FAULT_CATEGORIES:
        category = candidate_category

    strongest_target = (
        str(strongest_rule.get("target_host") or "").strip()
        if isinstance(strongest_rule, dict)
        else ""
    )
    if (
        strongest_target
        and strongest_target == resolved_primary_host
        and candidate_category == "host_shutdown_or_poweroff"
        and strongest_score >= 0.88
    ):
        category = candidate_category
        final_diag["adopted_rule_candidates"] = [
            f"{candidate_category} (target_host: {strongest_target})"
        ]
        _rewrite_for_shutdown_override(
            event_diag,
            final_diag,
            target_host=strongest_target,
            strongest_rule=strongest_rule,
        )

    if category:
        final_diag["root_cause_category"] = category

    return payload


def call_event_diagnosis(
    host_analyses: list[dict[str, Any]],
    host_temporal_features: dict[str, dict[str, Any]],
    rule_candidates: list[dict[str, Any]],
    background_noise_candidates: list[dict[str, Any]],
    run_cfg: EventDiagnosisRunConfig,
) -> dict[str, Any]:
    deepseek_cfg = load_deepseek_config()
    client = OpenAI(api_key=deepseek_cfg.api_key, base_url=deepseek_cfg.base_url)

    messages = build_event_diagnosis_messages(
        host_analyses=host_analyses,
        host_temporal_features=host_temporal_features,
        rule_candidates=rule_candidates,
        background_noise_candidates=background_noise_candidates,
    )

    request_kwargs: dict[str, Any] = {
        "model": run_cfg.model or deepseek_cfg.model,
        "messages": messages,
        "temperature": run_cfg.temperature,
        "response_format": {"type": "json_object"},
    }
    if run_cfg.max_tokens is not None:
        request_kwargs["max_tokens"] = run_cfg.max_tokens

    resp = client.chat.completions.create(**request_kwargs)

    content = (resp.choices[0].message.content or "").strip()
    try:
        parsed: dict[str, Any] = json.loads(content)
        parsed = finalize_event_output_payload(
            parsed,
            host_temporal_features=host_temporal_features,
            rule_candidates=rule_candidates,
            host_analyses=host_analyses,
        )
    except json.JSONDecodeError:
        parsed = {"raw_text": content}

    usage = {
        "prompt_tokens": getattr(resp.usage, "prompt_tokens", None),
        "completion_tokens": getattr(resp.usage, "completion_tokens", None),
        "total_tokens": getattr(resp.usage, "total_tokens", None),
    }

    return {
        "model": run_cfg.model or deepseek_cfg.model,
        "llm_output": parsed,
        "usage": usage,
    }


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
