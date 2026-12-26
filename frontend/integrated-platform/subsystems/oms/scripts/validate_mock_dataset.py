#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate stage-2 mock benchmark specs, manifests, packet trees, and prompt packs."
    )
    parser.add_argument(
        "--spec-dir",
        default="data/mock/specs",
        help="Directory containing mock spec JSON files.",
    )
    parser.add_argument(
        "--service-input-root",
        default="data/mock/service-inputs",
        help="Directory containing mock service-input trees.",
    )
    parser.add_argument(
        "--prompt-root",
        default="data/mock/prompts",
        help="Directory containing per-case mock prompt packs.",
    )
    parser.add_argument(
        "--report",
        default="data/mock/validation_report.json",
        help="Output validation report JSON path.",
    )
    return parser


def main() -> int:
    from diagnosis.stage2_support import (
        build_case_specs,
        read_json,
        validate_mock_case,
        write_json,
    )

    args = build_parser().parse_args()

    spec_dir = (PROJECT_ROOT / args.spec_dir).resolve()
    service_input_root = (PROJECT_ROOT / args.service_input_root).resolve()
    prompt_root = (PROJECT_ROOT / args.prompt_root).resolve()
    report_path = (PROJECT_ROOT / args.report).resolve()

    if not spec_dir.exists():
        raise SystemExit(f"Spec dir not found: {spec_dir}")
    if not service_input_root.exists():
        raise SystemExit(f"Service input root not found: {service_input_root}")

    spec_paths = sorted(spec_dir.glob("*.json"), key=lambda path: path.name)
    if not spec_paths:
        raise SystemExit(f"No spec files found under {spec_dir}")

    expected_specs = build_case_specs()
    expected_case_ids = {
        str(spec.get("case_id") or "") for spec in expected_specs if str(spec.get("case_id") or "")
    }
    expected_split_counts: Counter[str] = Counter(
        str(spec.get("dataset_split") or "unknown") for spec in expected_specs
    )

    split_counts: Counter[str] = Counter()
    case_results: list[dict] = []
    all_errors: list[str] = []

    for spec_path in spec_paths:
        spec = read_json(spec_path)
        case_id = str(spec.get("case_id") or spec_path.stem)
        split_counts[str(spec.get("dataset_split") or "unknown")] += 1
        errors = validate_mock_case(
            spec=spec,
            case_root=service_input_root / case_id,
            prompt_path=prompt_root / f"{case_id}.json",
        )
        case_results.append(
            {
                "case_id": case_id,
                "dataset_split": spec.get("dataset_split"),
                "ok": not errors,
                "error_count": len(errors),
                "errors": errors,
            }
        )
        all_errors.extend(errors)

    aggregate_errors: list[str] = []
    actual_case_ids = {path.stem for path in spec_paths}
    missing_specs = sorted(expected_case_ids - actual_case_ids)
    extra_specs = sorted(actual_case_ids - expected_case_ids)
    if missing_specs:
        aggregate_errors.append(f"Missing spec cases: {missing_specs}")
    if extra_specs:
        aggregate_errors.append(f"Unexpected spec cases: {extra_specs}")
    if len(spec_paths) != len(expected_case_ids):
        aggregate_errors.append(
            f"Expected {len(expected_case_ids)} cases, found {len(spec_paths)}"
        )
    for split_name, expected_count in expected_split_counts.items():
        actual_count = int(split_counts.get(split_name, 0))
        if actual_count != expected_count:
            aggregate_errors.append(
                f"Expected {expected_count} cases in split {split_name}, found {actual_count}"
            )

    actual_input_dirs = {
        path.name for path in service_input_root.iterdir() if path.is_dir()
    }
    missing_input_dirs = sorted(expected_case_ids - actual_input_dirs)
    extra_input_dirs = sorted(actual_input_dirs - expected_case_ids)
    if missing_input_dirs:
        aggregate_errors.append(f"Missing service-input case dirs: {missing_input_dirs}")
    if extra_input_dirs:
        aggregate_errors.append(f"Unexpected service-input case dirs: {extra_input_dirs}")

    if prompt_root.exists():
        actual_prompt_ids = {path.stem for path in prompt_root.glob("*.json")}
        missing_prompts = sorted(expected_case_ids - actual_prompt_ids)
        extra_prompts = sorted(actual_prompt_ids - expected_case_ids)
        if missing_prompts:
            aggregate_errors.append(f"Missing prompt packs: {missing_prompts}")
        if extra_prompts:
            aggregate_errors.append(f"Unexpected prompt packs: {extra_prompts}")

    all_errors.extend(aggregate_errors)
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "spec_count": len(spec_paths),
        "split_counts": dict(split_counts),
        "aggregate_errors": aggregate_errors,
        "case_results": case_results,
        "ok": not all_errors,
        "total_error_count": len(all_errors),
    }
    write_json(report_path, report)

    print(f"Cases checked: {len(spec_paths)}")
    print(f"Split counts: {dict(split_counts)}")
    print(f"Validation report: {report_path}")
    if all_errors:
        print(f"Validation failed with {len(all_errors)} error(s).")
        for item in all_errors[:20]:
            print(f"- {item}")
        return 1

    print("Validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
