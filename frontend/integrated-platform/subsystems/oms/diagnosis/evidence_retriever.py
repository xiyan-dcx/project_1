from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

SERVICE_ROLE_HINTS = {
    "pengyun-console": "集群管理控制台服务，常见于管理请求与状态展示链路。",
    "pengyun-datanode": "数据节点服务，负责数据副本、存储读写与磁盘相关流程。",
    "pengyun-deployment_daemon": "部署守护进程，负责组件部署、拉起与版本发布动作。",
    "pengyun-drivercontainer": "驱动容器服务，承载客户端访问与驱动生命周期。",
    "pengyun-facade_restful_proxy": "REST 代理入口，负责北向 API 转发与请求聚合。",
    "pengyun-infocenter": "元数据与协调中心，负责集群元信息与状态协调。",
    "pengyun-instancehub": "实例注册与发现服务，维护实例心跳与拓扑可见性。",
    "pengyun-monitor_server": "监控与事件汇聚服务，负责告警/事件采集与监控统计。",
    "pengyun-system_daemon": "系统守护进程，负责主机级系统事件与守护逻辑。",
}

KEYWORD_PATTERNS = {
    "timeout": re.compile(
        r"\b(timeout|timed\s*out|ReadTimeoutException)\b", re.IGNORECASE
    ),
    "refused": re.compile(r"\b(refused|connection\s*refused)\b", re.IGNORECASE),
    "disconnect": re.compile(
        r"\b(disconnect|inactive|channel\s+broken|close\s+the\s+socket)\b",
        re.IGNORECASE,
    ),
    "unreachable": re.compile(
        r"\b(unreachable|not\s+reachable|cannot\s+reach)\b", re.IGNORECASE
    ),
    "reconnect": re.compile(
        r"\b(reconnect|re-?connect|retry\s+connect)\b", re.IGNORECASE
    ),
    "exception": re.compile(r"\b(exception|error|failed)\b", re.IGNORECASE),
}

STATE_CHANGE_PATTERNS = {
    "reachable_change": re.compile(
        r"reachable\s+changed\s+from\s+\w+\s+to\s+\w+", re.IGNORECASE
    ),
    "channel_inactive": re.compile(
        r"\b(channelInactive|inactive\s+the\s+channel|no\s+heartbeat)\b", re.IGNORECASE
    ),
    "lease_extend_failed": re.compile(
        r"can\s+not\s+extend\s+the\s+lease", re.IGNORECASE
    ),
}


@dataclass
class EvidenceItem:
    score: float
    timestamp: str | None
    level: str | None
    thread: str | None
    module: str | None
    line_no: int | None
    message: str
    raw_line: str
    keywords: list[str]
    state_changes: list[str]
    source_file: str

    def to_dict(self, include_raw_line: bool = False) -> dict:
        payload = {
            "score": round(self.score, 3),
            "timestamp": self.timestamp,
            "level": self.level,
            "thread": self.thread,
            "module": self.module,
            "line_no": self.line_no,
            "message": self.message,
            "keywords": self.keywords,
            "state_changes": self.state_changes,
            "source_file": self.source_file,
        }
        if include_raw_line:
            payload["raw_line"] = self.raw_line
        return payload


def iter_jsonl_files(root: Path) -> list[Path]:
    return sorted(root.rglob("*.jsonl"), key=lambda p: str(p))


def normalize_message_for_dedup(message: str) -> str:
    text = message.lower().strip()
    text = re.sub(r"ii\[\d+\]", "ii[#]", text)
    text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "ip", text)
    text = re.sub(r"\d+", "#", text)
    text = re.sub(r"\s+", " ", text)
    return text


def record_score(record: dict) -> tuple[float, list[str], list[str]]:
    message = str(record.get("message") or "")
    level = str(record.get("level") or "UNKNOWN").upper()

    score = 0.0
    if level == "ERROR":
        score += 5.0
    elif level == "WARN":
        score += 2.5
    elif level == "INFO":
        score += 0.5

    matched_keywords: list[str] = []
    for key, pattern in KEYWORD_PATTERNS.items():
        if pattern.search(message):
            score += 2.0
            matched_keywords.append(key)

    matched_states: list[str] = []
    for key, pattern in STATE_CHANGE_PATTERNS.items():
        if pattern.search(message):
            score += 1.5
            matched_states.append(key)

    if not bool(record.get("parse_ok")):
        score -= 1.0

    return score, matched_keywords, matched_states


def minute_bucket(timestamp: str | None) -> str:
    if not timestamp:
        return "unknown"
    # ISO-like: 2026-01-28T13:42:05.249
    return timestamp[:16] if len(timestamp) >= 16 else timestamp


def build_inputs(
    parsed_event_root: Path,
    features_report_path: Path | None = None,
    evidence_per_service: int = 12,
    limit_files: int = 0,
    event_id: str | None = None,
    include_raw_line: bool = False,
    show_progress: bool = False,
) -> dict:
    files = iter_jsonl_files(parsed_event_root)
    if limit_files > 0:
        files = files[:limit_files]

    feature_map: dict[tuple[str, str, str], dict] = {}
    if features_report_path and features_report_path.exists():
        feature_report = json.loads(features_report_path.read_text(encoding="utf-8"))
        for item in feature_report.get("features", []):
            key = (
                item.get("event_id", ""),
                item.get("host_ip", ""),
                item.get("service", ""),
            )
            feature_map[key] = item

    summarization_inputs: list[dict] = []

    resolved_event_id = event_id or parsed_event_root.name

    total_files = len(files)
    for index, file_path in enumerate(files, start=1):
        relative_path = file_path.relative_to(parsed_event_root).as_posix()
        if show_progress:
            print(f"[{index}/{total_files}] Building evidence packet: {relative_path}")

        records: list[dict] = []
        level_counts = Counter()
        keyword_counts = Counter()
        state_counts = Counter()
        window_counts = Counter()

        with file_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                records.append(record)
                level_counts[str(record.get("level") or "UNKNOWN").upper()] += 1

        if not records:
            continue

        record_event_id = str(records[0].get("event_id") or resolved_event_id)
        if record_event_id != resolved_event_id:
            raise ValueError(
                f"Mixed event detected in single-event build: expected {resolved_event_id}, got {record_event_id}"
            )

        host_ip = str(records[0].get("host_ip") or "unknown_host")
        service = str(records[0].get("service") or "unknown_service")
        public_source_path = relative_path

        candidates: list[EvidenceItem] = []
        for record in records:
            score, matched_keywords, matched_states = record_score(record)
            for key in matched_keywords:
                keyword_counts[key] += 1
            for key in matched_states:
                state_counts[key] += 1

            if score <= 0:
                continue

            bucket = minute_bucket(record.get("timestamp"))
            window_counts[bucket] += 1

            candidates.append(
                EvidenceItem(
                    score=score,
                    timestamp=record.get("timestamp"),
                    level=record.get("level"),
                    thread=record.get("thread"),
                    module=record.get("module"),
                    line_no=record.get("line_no"),
                    message=str(record.get("message") or ""),
                    raw_line=str(record.get("raw_line") or ""),
                    keywords=matched_keywords,
                    state_changes=matched_states,
                    source_file=public_source_path,
                )
            )

        candidates.sort(key=lambda x: (-x.score, x.timestamp or "", x.line_no or 0))

        deduped: list[EvidenceItem] = []
        seen_keys: set[str] = set()
        for item in candidates:
            dedup_key = normalize_message_for_dedup(item.message)
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            deduped.append(item)
            if len(deduped) >= evidence_per_service:
                break

        key = (record_event_id, host_ip, service)
        feature_item = feature_map.get(key)
        if feature_item is not None:
            feature_item = {
                k: v
                for k, v in feature_item.items()
                if k not in {"event_id", "host_ip", "service"}
            }

        top_windows = [
            {"minute": minute, "count": count}
            for minute, count in window_counts.most_common(10)
        ]
        service_packet = {
            "host_ip": host_ip,
            "service": service,
            "service_role": SERVICE_ROLE_HINTS.get(
                service, "未知服务角色，需结合实际系统定义。"
            ),
            "feature_summary": feature_item,
            "source_file": public_source_path,
            "record_count": len(records),
            "rule_summary": {
                "level_counts": dict(level_counts),
                "keyword_counts": dict(keyword_counts),
                "state_change_counts": dict(state_counts),
                "top_time_windows": top_windows,
            },
            "evidence": [
                item.to_dict(include_raw_line=include_raw_line) for item in deduped
            ],
        }
        summarization_inputs.append(service_packet)

    metadata = {
        "include_raw_line": include_raw_line,
        "parsed_event_root": parsed_event_root.as_posix(),
        "packet_count": len(summarization_inputs),
    }

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "parsed_root": parsed_event_root.as_posix(),
        "parsed_files": len(files),
        "build_options": metadata,
        "summarization_inputs": sorted(
            summarization_inputs,
            key=lambda x: (x["host_ip"], x["service"], x["source_file"]),
        ),
    }


def write_inputs_tree(report: dict, output_root: Path) -> None:
    output_root.mkdir(parents=True, exist_ok=True)

    def compact_packet_relative_path(source_file: str) -> Path:
        source_path = Path(source_file)
        filename = source_path.name
        if filename.endswith(".jsonl"):
            filename = filename[: -len(".jsonl")]
        return source_path.with_name(f"{filename}.input.json")

    packet_files: list[str] = []
    for packet in report.get("summarization_inputs", []):
        source_file = str(packet.get("source_file") or "unknown/unknown")
        packet_relative_path = compact_packet_relative_path(source_file)
        packet_path = output_root / packet_relative_path
        packet_path.parent.mkdir(parents=True, exist_ok=True)
        packet_path.write_text(
            json.dumps(packet, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        packet_files.append(packet_relative_path.as_posix())

    guide_file = output_root / "README.md"
    if guide_file.exists():
        guide_file.unlink()

    manifest = {
        "generated_at": report.get("generated_at"),
        "parsed_root": report.get("parsed_root"),
        "parsed_files": report.get("parsed_files"),
        "build_options": report.get("build_options", {}),
        "packet_files": sorted(packet_files),
    }
    (output_root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
