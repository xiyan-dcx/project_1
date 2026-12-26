#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class ParsePattern:
    name: str
    regex: re.Pattern[str]
    time_formats: list[str]
    module_line_from_py_meta_regex: re.Pattern[str] | None = None


def iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for base, _dirs, filenames in os.walk(root):
        for name in filenames:
            if name.endswith(".swp"):
                continue
            if name.endswith(".gz"):
                continue
            files.append(Path(base) / name)
    return sorted(files, key=lambda p: str(p))


def _detect_encoding(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if data.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32-le"
    if data.startswith(b"\x00\x00\xfe\xff"):
        return "utf-32-be"
    if data.startswith(b"\xff\xfe"):
        return "utf-16-le"
    if data.startswith(b"\xfe\xff"):
        return "utf-16-be"

    if not data:
        return "utf-8"

    nul_count = data.count(b"\x00")
    if nul_count / len(data) > 0.1:
        odd_nul = sum(1 for i in range(1, len(data), 2) if data[i] == 0)
        even_nul = sum(1 for i in range(0, len(data), 2) if data[i] == 0)
        return "utf-16-le" if odd_nul >= even_nul else "utf-16-be"

    return "utf-8"


def _to_python_named_group_regex(regex: str) -> str:
    return re.sub(r"\(\?<([a-zA-Z_][a-zA-Z0-9_]*)>", r"(?P<\1>", regex)


def load_patterns(path: Path) -> list[ParsePattern]:
    config = json.loads(path.read_text(encoding="utf-8"))
    ordered_names = ["python_like", "spring_like", "java_like"]

    patterns: list[ParsePattern] = []
    for name in ordered_names:
        raw = config.get(name)
        if raw is None:
            continue

        regex = re.compile(_to_python_named_group_regex(raw["regex"]))
        py_meta_regex = raw.get("module_line_from_py_meta_regex")
        module_line_from_py_meta_regex = (
            re.compile(_to_python_named_group_regex(py_meta_regex))
            if py_meta_regex
            else None
        )

        patterns.append(
            ParsePattern(
                name=name,
                regex=regex,
                time_formats=list(raw.get("time_formats", [])),
                module_line_from_py_meta_regex=module_line_from_py_meta_regex,
            )
        )

    if not patterns:
        raise ValueError(f"No parse patterns loaded from: {path}")
    return patterns


def normalize_timestamp(raw_ts: str, time_formats: list[str]) -> str | None:
    for fmt in time_formats:
        try:
            dt = datetime.strptime(raw_ts, fmt)
            return dt.isoformat(timespec="milliseconds")
        except ValueError:
            continue
    return None


def parse_single_line(line: str, patterns: list[ParsePattern]) -> dict:
    if not line.strip():
        return {
            "format_type": "unknown",
            "timestamp": None,
            "level": None,
            "thread": None,
            "module": None,
            "module_line": None,
            "message": "",
            "parse_ok": False,
            "parse_error": "empty_line",
        }

    for pattern in patterns:
        match = pattern.regex.match(line)
        if match is None:
            continue

        groups = match.groupdict()
        level = groups.get("level")
        timestamp = normalize_timestamp(groups.get("ts", ""), pattern.time_formats)
        module_line_value: int | None = None

        raw_module_line = groups.get("module_line")
        if raw_module_line and raw_module_line.isdigit():
            module_line_value = int(raw_module_line)

        if pattern.name == "python_like" and pattern.module_line_from_py_meta_regex:
            py_meta = groups.get("py_meta", "")
            py_meta_match = pattern.module_line_from_py_meta_regex.match(py_meta)
            if py_meta_match is not None:
                parsed = py_meta_match.groupdict().get("module_line")
                if parsed and parsed.isdigit():
                    module_line_value = int(parsed)

        return {
            "format_type": pattern.name,
            "timestamp": timestamp,
            "level": level.upper() if level else None,
            "thread": groups.get("thread"),
            "module": groups.get("module"),
            "module_line": module_line_value,
            "message": (groups.get("message") or "").strip(),
            "parse_ok": timestamp is not None,
            "parse_error": None if timestamp is not None else "timestamp_unmatched",
        }

    return {
        "format_type": "unknown",
        "timestamp": None,
        "level": None,
        "thread": None,
        "module": None,
        "module_line": None,
        "message": line,
        "parse_ok": False,
        "parse_error": "no_pattern_matched",
    }


def is_stack_like_line(line: str) -> bool:
    stripped = line.strip()
    if line.startswith("\t"):
        return True
    if stripped.startswith("at "):
        return True
    if stripped.startswith("Caused by:"):
        return True
    if stripped.startswith("Suppressed:"):
        return True
    if re.match(r"^\.\.\.\s+\d+\s+more$", stripped):
        return True
    return False


def is_exception_header_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False

    if re.match(r"^[a-zA-Z0-9_.$]+(?:Exception|Error):", stripped):
        return True
    if stripped.startswith("Caused by:"):
        return True
    if stripped.startswith("org.") and ("Exception" in stripped or "Error" in stripped):
        return True
    return False


def should_start_event_block_merge(service: str, message: str) -> bool:
    target_services = {"pengyun-system_daemon", "pengyun-monitor_server"}
    if service not in target_services:
        return False

    markers = (
        "eventLogInfo=",
        "eventLog='",
        "EventDataInfo{",
        "event data is older. will be threw. log:[",
        "log:[",
        "we got NETCARD_DELAY event data",
        "we got NETWORK_DROPPED event data",
    )
    return any(marker in message for marker in markers)


def is_event_block_kv_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    return re.match(r"^[',\s]*[A-Za-z_][A-Za-z0-9_]*=", stripped) is not None


def is_event_block_meta_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if stripped in {"]", ", EOQ", "EOQ", "', EOQ", "', EOQ'"}:
        return True
    if stripped.startswith(", EOQ"):
        return True
    if stripped.startswith("', EOQ"):
        return True
    return False


def is_continuation_line(
    line: str,
    patterns: list[ParsePattern],
    previous_level: str | None,
) -> bool:
    stripped = line.strip()
    if not stripped:
        return False

    for pattern in patterns:
        if pattern.regex.match(line):
            return False

    if is_stack_like_line(line):
        return True
    if is_exception_header_line(line):
        return True
    if stripped.startswith("blj: request:"):
        return True

    if previous_level == "ERROR":
        return True
        # 添加Hadoop特定判断
    if line.strip().startswith('at ') or line.strip().startswith('Caused by:'):
        return True
        # 新增：Hadoop堆栈跟踪
    if line.strip().startswith('    ') and previous_level in ['ERROR', 'WARN']:
        return True
        # 新增：Hadoop配置信息续行
    if line.strip().startswith('...') and previous_level in ['INFO']:
        return True
    return False
    return False


def path_meta(
    event_id: str, src_event_root: Path, file_path: Path
) -> tuple[str, str, str, str]:
    rel = file_path.relative_to(src_event_root)
    parts = rel.parts

    host_ip = parts[0] if len(parts) >= 1 else "unknown_host"
    service = parts[1] if len(parts) >= 2 else "unknown_service"
    log_file = parts[-1] if parts else file_path.name
    return event_id, host_ip, service, log_file


def parse_file(
    event_id: str,
    src_event_root: Path,
    file_path: Path,
    patterns: list[ParsePattern],
    dst_event_root: Path,
) -> dict:
    rel = file_path.relative_to(src_event_root)
    dst_jsonl = dst_event_root / rel.parent / f"{file_path.name}.jsonl"
    dst_jsonl.parent.mkdir(parents=True, exist_ok=True)

    event_id, host_ip, service, log_file = path_meta(
        event_id, src_event_root, file_path
    )

    total_lines = 0
    ok_lines = 0
    bad_lines = 0
    emitted_records = 0
    merged_continuation_lines = 0
    merged_event_block_lines = 0
    format_counts: dict[str, int] = {
        "java_like": 0,
        "python_like": 0,
        "spring_like": 0,
        "unknown": 0,
    }

    with file_path.open("rb") as f:
        raw_bytes = f.read()
    encoding = _detect_encoding(raw_bytes)
    text = raw_bytes.decode(encoding, errors="replace").replace("\x00", "")

    all_lines = text.splitlines()
    total_lines = sum(1 for line in all_lines if line.strip())

    with dst_jsonl.open("w", encoding="utf-8") as out:
        idx = 0
        while idx < len(all_lines):
            source_line_no = idx + 1
            line = all_lines[idx]
            if not line.strip():
                idx += 1
                continue
            parsed = parse_single_line(line, patterns)

            merged_raw_lines = [line]
            merged_message_lines = [parsed["message"]] if parsed["message"] else []

            if parsed["parse_ok"]:
                next_idx = idx + 1
                event_block_mode = should_start_event_block_merge(
                    service, parsed.get("message") or ""
                )
                while next_idx < len(all_lines):
                    candidate = all_lines[next_idx]

                    if not candidate.strip():
                        has_next = next_idx + 1 < len(all_lines)
                        if has_next and is_stack_like_line(all_lines[next_idx + 1]):
                            merged_raw_lines.append(candidate)
                            merged_continuation_lines += 1
                            next_idx += 1
                            continue

                    if not is_continuation_line(candidate, patterns, parsed["level"]):
                        if event_block_mode and (
                            is_event_block_kv_line(candidate)
                            or is_event_block_meta_line(candidate)
                        ):
                            merged_raw_lines.append(candidate)
                            stripped_candidate = candidate.strip()
                            if stripped_candidate:
                                merged_message_lines.append(stripped_candidate)

                            merged_continuation_lines += 1
                            merged_event_block_lines += 1
                            next_idx += 1
                            continue
                        break

                    merged_raw_lines.append(candidate)
                    stripped_candidate = candidate.strip()
                    if stripped_candidate:
                        merged_message_lines.append(stripped_candidate)

                    merged_continuation_lines += 1
                    next_idx += 1

                if merged_message_lines:
                    parsed["message"] = "\n".join(merged_message_lines)
                idx = next_idx
            else:
                idx += 1

            format_counts[parsed["format_type"]] = (
                format_counts.get(parsed["format_type"], 0) + 1
            )

            if parsed["parse_ok"]:
                ok_lines += 1
            else:
                bad_lines += 1

            emitted_records += 1
            record = {
                "event_id": event_id,
                "host_ip": host_ip,
                "service": service,
                "log_file": log_file,
                "line_no": source_line_no,
                "format_type": parsed["format_type"],
                "timestamp": parsed["timestamp"],
                "level": parsed["level"],
                "thread": parsed["thread"],
                "module": parsed["module"],
                "module_line": parsed["module_line"],
                "message": parsed["message"],
                "raw_line": "\n".join(merged_raw_lines),
                "parse_ok": parsed["parse_ok"],
                "parse_error": parsed["parse_error"],
            }
            out.write(json.dumps(record, ensure_ascii=False) + "\n")

    if emitted_records == 0:
        if dst_jsonl.exists():
            dst_jsonl.unlink()
        return {
            "relative_path": rel.as_posix(),
            "encoding": encoding,
            "total_lines": total_lines,
            "emitted_records": 0,
            "merged_continuation_lines": 0,
            "merged_event_block_lines": 0,
            "parse_ok_lines": 0,
            "bad_line_count": 0,
            "parse_ok_rate": 0.0,
            "parse_ok_rate_emitted": 0.0,
            "format_counts": format_counts,
            "output_jsonl": None,
            "skipped": True,
            "skip_reason": "empty_or_no_valid_log_lines",
        }

    parse_ok_rate = (ok_lines / total_lines) if total_lines else 0.0
    parse_ok_rate_emitted = (ok_lines / emitted_records) if emitted_records else 0.0
    return {
        "relative_path": rel.as_posix(),
        "encoding": encoding,
        "total_lines": total_lines,
        "emitted_records": emitted_records,
        "merged_continuation_lines": merged_continuation_lines,
        "merged_event_block_lines": merged_event_block_lines,
        "parse_ok_lines": ok_lines,
        "bad_line_count": bad_lines,
        "parse_ok_rate": round(parse_ok_rate, 6),
        "parse_ok_rate_emitted": round(parse_ok_rate_emitted, 6),
        "format_counts": format_counts,
        "output_jsonl": dst_jsonl.as_posix(),
        "skipped": False,
        "skip_reason": None,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Parse dbsLogs into normalized JSONL records and a parse report."
    )
    parser.add_argument(
        "--event-dir",
        required=True,
        help="Source logs directory of ONE event, e.g. data/processed/dbsLogs_nul_cleaned/<event_id>.",
    )
    parser.add_argument(
        "--dst-root",
        default="experiments/output/parse/parsed",
        help="Output root for parsed JSONL files. Parsed files are written under <dst-root>/<event_id>/...",
    )
    parser.add_argument(
        "--patterns",
        default="diagnosis/schema/log_parse_patterns.json",
        help="JSON file with parsing regex patterns.",
    )
    parser.add_argument(
        "--report",
        default="",
        help="Parse summary report JSON path. Default: experiments/output/parse/reports/dbsLogs_parse_report.<event_id>.json",
    )
    parser.add_argument(
        "--limit-files",
        type=int,
        default=0,
        help="Only parse first N files for debugging; 0 means all files.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()

    src_event_root = Path(args.event_dir).resolve()
    event_id = src_event_root.name
    dst_root = Path(args.dst_root).resolve()
    dst_event_root = dst_root / event_id
    patterns_path = Path(args.patterns).resolve()
    if args.report.strip():
        report_path = Path(args.report).resolve()
    else:
        report_path = (
            Path("experiments/output/parse/reports")
            / f"dbsLogs_parse_report.{event_id}.json"
        ).resolve()

    if not src_event_root.exists() or not src_event_root.is_dir():
        raise SystemExit(f"Invalid --event-dir directory: {src_event_root}")
    if not patterns_path.exists() or not patterns_path.is_file():
        raise SystemExit(f"Invalid --patterns file: {patterns_path}")

    patterns = load_patterns(patterns_path)
    files = iter_files(src_event_root)
    if args.limit_files > 0:
        files = files[: args.limit_files]

    dst_event_root.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    file_reports: list[dict] = []
    agg_total_lines = 0
    agg_emitted_records = 0
    agg_merged_continuation_lines = 0
    agg_merged_event_block_lines = 0
    agg_ok_lines = 0
    agg_bad_lines = 0
    skipped_files: list[dict] = []

    total_files = len(files)
    for index, file_path in enumerate(files, start=1):
        rel = file_path.relative_to(src_event_root).as_posix()
        print(f"[{index}/{total_files}] Parsing: {rel}")
        one = parse_file(event_id, src_event_root, file_path, patterns, dst_event_root)
        if one.get("skipped"):
            skipped_files.append(
                {
                    "relative_path": one.get("relative_path"),
                    "reason": one.get("skip_reason"),
                }
            )
            continue
        file_reports.append(one)
        agg_total_lines += one["total_lines"]
        agg_emitted_records += one["emitted_records"]
        agg_merged_continuation_lines += one["merged_continuation_lines"]
        agg_merged_event_block_lines += one["merged_event_block_lines"]
        agg_ok_lines += one["parse_ok_lines"]
        agg_bad_lines += one["bad_line_count"]

    aggregate_rate = (agg_ok_lines / agg_total_lines) if agg_total_lines else 0.0
    aggregate_rate_emitted = (
        (agg_ok_lines / agg_emitted_records) if agg_emitted_records else 0.0
    )
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "event_id": event_id,
        "source_root": src_event_root.as_posix(),
        "output_root": dst_event_root.as_posix(),
        "patterns_file": patterns_path.as_posix(),
        "input_files_total": len(files),
        "parsed_files": len(file_reports),
        "skipped_files": skipped_files,
        "aggregate": {
            "total_lines": agg_total_lines,
            "emitted_records": agg_emitted_records,
            "merged_continuation_lines": agg_merged_continuation_lines,
            "merged_event_block_lines": agg_merged_event_block_lines,
            "parse_ok_lines": agg_ok_lines,
            "bad_line_count": agg_bad_lines,
            "parse_ok_rate": round(aggregate_rate, 6),
            "parse_ok_rate_emitted": round(aggregate_rate_emitted, 6),
        },
        "files": file_reports,
    }
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"Parsed files: {len(file_reports)}")
    print(f"Aggregate parse_ok_rate: {round(aggregate_rate, 6)}")
    print(f"Report: {report_path}")
    print(f"JSONL output root: {dst_event_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
