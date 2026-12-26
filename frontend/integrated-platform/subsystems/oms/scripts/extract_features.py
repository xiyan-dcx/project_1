#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract service-level diagnosis features from parsed JSONL logs."
    )
    parser.add_argument(
        "--event-dir",
        required=True,
        help="Parsed JSONL directory of ONE event, e.g. data/processed/dbsLogs_parsed/<event_id>.",
    )
    parser.add_argument(
        "--report",
        default="",
        help="Output JSON report path. Default: experiments/output/feature-extract/reports/dbsLogs_features_report.<event_id>.json",
    )
    parser.add_argument(
        "--limit-files",
        type=int,
        default=0,
        help="Only process first N JSONL files (0 means all files).",
    )
    return parser


def main() -> int:
    from diagnosis.feature_extractor import extract_features, write_feature_report

    args = build_parser().parse_args()

    src_event_dir = Path(args.event_dir).resolve()
    event_id = src_event_dir.name
    if args.report.strip():
        report_path = Path(args.report).resolve()
    else:
        report_path = (
            Path("experiments/output/feature-extract/reports")
            / f"dbsLogs_features_report.{event_id}.json"
        ).resolve()

    if not src_event_dir.exists() or not src_event_dir.is_dir():
        raise SystemExit(f"Invalid --event-dir directory: {src_event_dir}")

    report = extract_features(
        parsed_root=src_event_dir,
        limit_files=args.limit_files,
        show_progress=True,
    )
    event_ids = sorted(
        {
            str(item.get("event_id") or "")
            for item in report.get("features", [])
            if str(item.get("event_id") or "")
        }
    )
    if len(event_ids) > 1:
        raise SystemExit(
            f"Expected single event features, but found multiple events: {event_ids}"
        )
    if event_ids and event_ids[0] != event_id:
        raise SystemExit(
            f"Event mismatch: --event-dir name is {event_id}, but records contain {event_ids[0]}"
        )

    write_feature_report(report, report_path)

    print(f"Parsed JSONL files: {report['parsed_files']}")
    print(f"Feature groups (event-host-service): {len(report['features'])}")
    print(f"Aggregate parse_ok_rate: {report['aggregate']['parse_ok_rate']}")
    print(f"Report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
