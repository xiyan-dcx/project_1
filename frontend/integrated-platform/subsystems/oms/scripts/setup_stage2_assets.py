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
        description="Build stage-2 baseline assets, mock benchmark specs, prompt packs, and experiment configs."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing generated JSON files.",
    )
    return parser


def main() -> int:
    from diagnosis.stage2_support import (
        build_case_specs,
        build_experiment_configs,
        build_few_shot_examples,
        build_real_baseline,
        materialize_mock_case,
        write_json,
    )

    args = build_parser().parse_args()

    baseline_dir = PROJECT_ROOT / "experiments/baselines"
    config_dir = PROJECT_ROOT / "experiments/configs"
    spec_dir = PROJECT_ROOT / "data/mock/specs"
    service_inputs_root = PROJECT_ROOT / "data/mock/service-inputs"
    prompt_root = PROJECT_ROOT / "data/mock/prompts"
    few_shot_path = PROJECT_ROOT / "data/mock/few-shot/examples.json"

    for path in [baseline_dir, config_dir, spec_dir, service_inputs_root, prompt_root]:
        path.mkdir(parents=True, exist_ok=True)

    real_baseline = build_real_baseline(PROJECT_ROOT)
    write_json(baseline_dir / "real_baseline.json", real_baseline)
    print(f"Baseline written: {baseline_dir / 'real_baseline.json'}")

    few_shot_examples = build_few_shot_examples(PROJECT_ROOT, limit=10)
    write_json(few_shot_path, few_shot_examples)
    print(f"Few-shot examples written: {few_shot_path}")

    specs = build_case_specs()
    case_ids = {str(spec.get("case_id") or "") for spec in specs}

    stale_specs = [
        path for path in spec_dir.glob("*.json") if path.stem not in case_ids
    ]
    stale_prompts = [
        path for path in prompt_root.glob("*.json") if path.stem not in case_ids
    ]
    stale_service_inputs = [
        path for path in service_inputs_root.iterdir()
        if path.is_dir() and path.name not in case_ids
    ]
    for path in stale_specs:
        path.unlink()
    for path in stale_prompts:
        path.unlink()
    for path in stale_service_inputs:
        shutil.rmtree(path)
    if stale_specs or stale_prompts or stale_service_inputs:
        print(
            "Pruned stale stage-2 assets: "
            f"specs={len(stale_specs)}, prompts={len(stale_prompts)}, "
            f"service_inputs={len(stale_service_inputs)}"
        )

    for spec in specs:
        materialize_mock_case(
            spec=spec,
            spec_dir=spec_dir,
            service_inputs_root=service_inputs_root,
            prompt_root=prompt_root,
            few_shot_examples=few_shot_examples,
        )
    print(f"Mock cases materialized: {len(specs)}")

    configs = build_experiment_configs(project_root=PROJECT_ROOT, specs=specs)
    stale_configs = [
        path for path in config_dir.glob("*.json") if path.name not in set(configs.keys())
    ]
    for path in stale_configs:
        path.unlink()
    if stale_configs:
        print(f"Pruned stale config files: {len(stale_configs)}")
    for filename, payload in configs.items():
        write_json(config_dir / filename, payload)
        print(f"Config written: {config_dir / filename}")

    if args.force:
        print("Force flag acknowledged; generated files were overwritten.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
