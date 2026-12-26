#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clean generated experiment outputs for repeated runs."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only print targets without deleting.",
    )
    return parser


def collect_targets(project_root: Path) -> list[Path]:
    explicit_targets = [
        project_root / "experiments/output/parse",
        project_root / "experiments/output/feature-extract",
        project_root / "experiments/output/input-build",
        project_root / "experiments/output/digest",
        project_root / "data/processed/dbsLogs_parsed",
        project_root / "data/processed/dbsLogs_parsed_sample",
    ]

    wildcard_patterns = [
        "data/processed/dbsLogs_parse_report*.json",
        "data/processed/dbsLogs_features_report*.json",
        "data/processed/dbsLogs_llm_inputs*",
        "data/processed/dbsLogs_llm_outputs*",
    ]

    resolved: list[Path] = []
    seen: set[Path] = set()

    for path in explicit_targets:
        if path in seen:
            continue
        resolved.append(path)
        seen.add(path)

    for pattern in wildcard_patterns:
        for path in sorted(project_root.glob(pattern), key=lambda p: p.as_posix()):
            if path in seen:
                continue
            resolved.append(path)
            seen.add(path)

    return resolved


def remove_path(path: Path, dry_run: bool) -> str:
    if not path.exists():
        return "SKIP (not found)"

    if dry_run:
        return "DRY-RUN"

    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    return "REMOVED"


def main() -> int:
    args = build_parser().parse_args()

    targets = collect_targets(PROJECT_ROOT)
    if not targets:
        print("No output targets configured.")
        return 0

    total = len(targets)
    removed = 0
    skipped = 0

    for index, path in enumerate(targets, start=1):
        status = remove_path(path, dry_run=args.dry_run)
        if status == "REMOVED":
            removed += 1
        elif status.startswith("SKIP"):
            skipped += 1

        relative = path.relative_to(PROJECT_ROOT).as_posix()
        print(f"[{index}/{total}] {status}: {relative}")

    mode = "dry-run" if args.dry_run else "clean"
    print(f"Mode: {mode}")
    print(f"Targets: {total}")
    print(f"Removed: {removed}")
    print(f"Skipped: {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
