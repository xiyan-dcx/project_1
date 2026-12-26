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
        description="Build LLM-ready summarization input packets for one event."
    )
    parser.add_argument(
        "--parsed-event-dir",
        required=True,
        help="Parsed JSONL directory of ONE event, e.g. data/processed/dbsLogs_parsed/<event_id>.",
    )
    parser.add_argument(
        "--features-report",
        default="",
        help="Feature report JSON path (optional). Default: experiments/output/feature-extract/reports/dbsLogs_features_report.<event_id>.json",
    )
    parser.add_argument(
        "--output-dir",
        default="experiments/output/input-build",
        help="Output directory root. Files are written as <host>/<service>/<log>.input.json plus manifest.json (no event README).",
    )
    parser.add_argument(
        "--evidence-per-service",
        type=int,
        default=12,
        help="Max deduplicated evidence lines kept for each service packet.",
    )
    parser.add_argument(
        "--limit-files",
        type=int,
        default=0,
        help="Only process first N parsed JSONL files (0 means all).",
    )
    parser.add_argument(
        "--include-raw-line",
        action="store_true",
        help="Include raw_line field in evidence payload (default: off).",
    )
    return parser


def main() -> int:
    from diagnosis.evidence_retriever import build_inputs, write_inputs_tree

    args = build_parser().parse_args()

    parsed_event_dir = Path(args.parsed_event_dir).resolve()
    output_root = Path(args.output_dir).resolve()

    if not parsed_event_dir.exists() or not parsed_event_dir.is_dir():
        raise SystemExit(f"Invalid --parsed-event-dir directory: {parsed_event_dir}")

    event_id = parsed_event_dir.name
    output_dir = output_root / event_id

    if args.features_report.strip():
        features_report = Path(args.features_report).resolve()
    else:
        features_report = (
            Path("experiments/output/feature-extract/reports")
            / f"dbsLogs_features_report.{event_id}.json"
        ).resolve()

    features_path = features_report if features_report.exists() else None
    report = build_inputs(
        parsed_event_root=parsed_event_dir,
        features_report_path=features_path,
        evidence_per_service=args.evidence_per_service,
        limit_files=args.limit_files,
        event_id=event_id,
        include_raw_line=args.include_raw_line,
        show_progress=True,
    )
    write_inputs_tree(report, output_dir)

    print(f"Parsed files: {report['parsed_files']}")
    print(f"Summarization packets: {len(report['summarization_inputs'])}")
    print(f"Output dir: {output_dir}")
    print(f"Manifest: {output_dir / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
