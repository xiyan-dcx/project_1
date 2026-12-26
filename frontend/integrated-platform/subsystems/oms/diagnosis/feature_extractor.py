from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from diagnosis.fault_taxonomy import extract_ipv4_addresses

INSTANCE_ID_PATTERN = re.compile(r"ii\[(\d+)\]")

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
class ServiceFeatureAccumulator:
    event_id: str
    host_ip: str
    service: str
    total_records: int = 0
    parse_ok_records: int = 0
    parse_bad_records: int = 0
    level_counts: Counter = field(default_factory=Counter)
    format_counts: Counter = field(default_factory=Counter)
    keyword_counts: Counter = field(default_factory=Counter)
    state_change_counts: Counter = field(default_factory=Counter)
    ip_counter: Counter = field(default_factory=Counter)
    instance_id_counter: Counter = field(default_factory=Counter)
    first_timestamp: str | None = None
    last_timestamp: str | None = None

    def update(self, record: dict) -> None:
        self.total_records += 1

        if record.get("parse_ok"):
            self.parse_ok_records += 1
        else:
            self.parse_bad_records += 1

        fmt = record.get("format_type") or "unknown"
        self.format_counts[fmt] += 1

        level = record.get("level") or "UNKNOWN"
        self.level_counts[level] += 1

        timestamp = record.get("timestamp")
        if isinstance(timestamp, str):
            if self.first_timestamp is None or timestamp < self.first_timestamp:
                self.first_timestamp = timestamp
            if self.last_timestamp is None or timestamp > self.last_timestamp:
                self.last_timestamp = timestamp

        message = record.get("message") or ""

        for key, pattern in KEYWORD_PATTERNS.items():
            if pattern.search(message):
                self.keyword_counts[key] += 1

        for key, pattern in STATE_CHANGE_PATTERNS.items():
            if pattern.search(message):
                self.state_change_counts[key] += 1

        for ip in extract_ipv4_addresses(message):
            self.ip_counter[ip] += 1

        for instance_id in INSTANCE_ID_PATTERN.findall(message):
            self.instance_id_counter[instance_id] += 1

    def to_dict(self) -> dict:
        parse_ok_rate = (
            self.parse_ok_records / self.total_records if self.total_records else 0.0
        )
        return {
            "event_id": self.event_id,
            "host_ip": self.host_ip,
            "service": self.service,
            "total_records": self.total_records,
            "parse_ok_records": self.parse_ok_records,
            "parse_bad_records": self.parse_bad_records,
            "parse_ok_rate": round(parse_ok_rate, 6),
            "first_timestamp": self.first_timestamp,
            "last_timestamp": self.last_timestamp,
            "level_counts": dict(self.level_counts),
            "format_counts": dict(self.format_counts),
            "keyword_counts": dict(self.keyword_counts),
            "state_change_counts": dict(self.state_change_counts),
            "top_ips": [
                {"ip": ip, "count": count}
                for ip, count in self.ip_counter.most_common(20)
            ],
            "top_instance_ids": [
                {"instance_id": instance_id, "count": count}
                for instance_id, count in self.instance_id_counter.most_common(20)
            ],
        }


def iter_jsonl_files(root: Path) -> list[Path]:
    return sorted(root.rglob("*.jsonl"), key=lambda p: str(p))


def _parse_iso_timestamp(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def extract_features(
    parsed_root: Path,
    limit_files: int = 0,
    show_progress: bool = False,
) -> dict:
    files = iter_jsonl_files(parsed_root)
    if limit_files > 0:
        files = files[:limit_files]

    accumulators: dict[tuple[str, str, str], ServiceFeatureAccumulator] = {}

    agg_total_records = 0
    agg_parse_ok_records = 0
    agg_parse_bad_records = 0
    agg_keyword_counts = Counter()
    agg_state_change_counts = Counter()

    host_first_ts: dict[str, datetime] = {}
    host_last_ts: dict[str, datetime] = {}
    host_records: Counter = Counter()
    host_services: dict[str, set[str]] = {}
    failure_edge_sources: dict[str, set[str]] = {}

    failure_keywords = {"timeout", "refused", "disconnect", "unreachable", "exception"}

    total_files = len(files)
    for index, path in enumerate(files, start=1):
        if show_progress:
            rel = path.relative_to(parsed_root).as_posix()
            print(f"[{index}/{total_files}] Extracting features: {rel}")
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue

                record = json.loads(line)
                host_ip = str(record.get("host_ip") or "unknown_host")
                service_name = str(record.get("service") or "unknown_service")
                key = (
                    str(record.get("event_id") or "unknown_event"),
                    host_ip,
                    service_name,
                )
                if key not in accumulators:
                    accumulators[key] = ServiceFeatureAccumulator(
                        event_id=key[0],
                        host_ip=key[1],
                        service=key[2],
                    )

                accumulators[key].update(record)

                host_records[host_ip] += 1
                host_services.setdefault(host_ip, set()).add(service_name)

                ts = _parse_iso_timestamp(str(record.get("timestamp") or ""))
                if ts is not None:
                    if host_ip not in host_first_ts or ts < host_first_ts[host_ip]:
                        host_first_ts[host_ip] = ts
                    if host_ip not in host_last_ts or ts > host_last_ts[host_ip]:
                        host_last_ts[host_ip] = ts

                agg_total_records += 1
                if record.get("parse_ok"):
                    agg_parse_ok_records += 1
                else:
                    agg_parse_bad_records += 1

                msg = record.get("message") or ""
                hit_failure = False
                for keyword, pattern in KEYWORD_PATTERNS.items():
                    if pattern.search(msg):
                        agg_keyword_counts[keyword] += 1
                        if keyword in failure_keywords:
                            hit_failure = True
                for keyword, pattern in STATE_CHANGE_PATTERNS.items():
                    if pattern.search(msg):
                        agg_state_change_counts[keyword] += 1

                if hit_failure:
                    for ip in extract_ipv4_addresses(msg):
                        if ip == host_ip:
                            continue
                        failure_edge_sources.setdefault(ip, set()).add(host_ip)

    flat_features = [
        acc.to_dict() for _, acc in sorted(accumulators.items(), key=lambda x: x[0])
    ]

    parse_ok_rate = (
        agg_parse_ok_records / agg_total_records if agg_total_records else 0.0
    )

    global_latest = max(host_last_ts.values()) if host_last_ts else None
    host_feature_rows: list[dict] = []
    known_hosts = set(host_records.keys())
    for host_ip in sorted(known_hosts):
        first_seen = host_first_ts.get(host_ip)
        last_seen = host_last_ts.get(host_ip)
        if global_latest is not None and last_seen is not None:
            gap_seconds = int(max((global_latest - last_seen).total_seconds(), 0))
        else:
            gap_seconds = None

        inbound_sources = {
            src
            for src in failure_edge_sources.get(host_ip, set())
            if src in known_hosts
        }
        abrupt_stop = bool(gap_seconds is not None and gap_seconds >= 120)

        host_feature_rows.append(
            {
                "host_ip": host_ip,
                "service_count": len(host_services.get(host_ip, set())),
                "record_count": int(host_records.get(host_ip, 0)),
                "first_seen_ts": first_seen.isoformat(timespec="seconds")
                if first_seen
                else None,
                "last_seen_ts": last_seen.isoformat(timespec="seconds")
                if last_seen
                else None,
                "last_seen_gap_seconds_to_global_latest": gap_seconds,
                "abrupt_stop_suspected": abrupt_stop,
                "failure_fanout_inbound_host_count": len(inbound_sources),
                "failure_fanout_inbound_hosts": sorted(inbound_sources),
            }
        )

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "parsed_root": parsed_root.as_posix(),
        "parsed_files": len(files),
        "aggregate": {
            "total_records": agg_total_records,
            "parse_ok_records": agg_parse_ok_records,
            "parse_bad_records": agg_parse_bad_records,
            "parse_ok_rate": round(parse_ok_rate, 6),
            "keyword_counts": dict(agg_keyword_counts),
            "state_change_counts": dict(agg_state_change_counts),
        },
        "features": flat_features,
        "host_features": host_feature_rows,
    }


def write_feature_report(report: dict, report_path: Path) -> None:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
