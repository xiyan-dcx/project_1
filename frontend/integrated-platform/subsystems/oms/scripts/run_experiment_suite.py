#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a stage-2 experiment suite over real and mock datasets."
    )
    parser.add_argument(
        "--config",
        required=True,
        help="Experiment config JSON under experiments/configs/.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate the matrix and emit a plan without calling any LLM stage.",
    )
    parser.add_argument(
        "--skip-unavailable-models",
        action="store_true",
        help="Skip model variants whose required environment placeholders are not available.",
    )
    parser.add_argument(
        "--fail-on-unavailable-models",
        action="store_true",
        help="Treat missing model environment placeholders as fatal errors.",
    )
    parser.add_argument(
        "--digest-workers",
        type=int,
        default=0,
        help="Override concurrent worker count for service-level digest calls.",
    )
    parser.add_argument(
        "--device-workers",
        type=int,
        default=0,
        help="Override concurrent worker count for host-level device analysis calls.",
    )
    return parser


def _capture_gpu_memory_mb() -> int | None:
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=memory.used",
                "--format=csv,noheader,nounits",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None

    values: list[int] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            values.append(int(float(line)))
        except ValueError:
            continue
    return max(values) if values else None


def _rewrite_rule_summary_from_evidence(evidence: list[dict[str, Any]]) -> dict[str, Any]:
    level_counts: Counter[str] = Counter()
    keyword_counts: Counter[str] = Counter()
    state_counts: Counter[str] = Counter()
    time_windows: Counter[str] = Counter()

    for item in evidence:
        level_counts[str(item.get("level") or "UNKNOWN")] += 1
        keyword_counts.update(str(x) for x in item.get("keywords", []) if str(x).strip())
        state_counts.update(
            str(x) for x in item.get("state_changes", []) if str(x).strip()
        )
        ts = str(item.get("timestamp") or "")
        minute = ts[:16] if len(ts) >= 16 else ts or "unknown"
        time_windows[minute] += 1

    return {
        "level_counts": dict(level_counts),
        "keyword_counts": dict(keyword_counts),
        "state_change_counts": dict(state_counts),
        "top_time_windows": [
            {"minute": minute, "count": count}
            for minute, count in time_windows.most_common(10)
        ],
    }


def _rewrite_evidence_for_packet(
    source_file: str,
    replacement_items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rewritten: list[dict[str, Any]] = []
    for index, item in enumerate(replacement_items, start=1):
        payload = dict(item)
        payload["source_file"] = source_file
        payload["line_no"] = 200 + index * 11
        rewritten.append(payload)
    return rewritten


def _materialize_context_variant(
    input_dir: Path,
    context_variant: dict[str, Any],
    run_dir: Path,
) -> Path:
    from diagnosis.stage2_support import read_json, write_json

    mode = str(context_variant.get("mode") or "passthrough")
    if mode == "passthrough":
        return input_dir

    derived_dir = run_dir / "derived-inputs" / input_dir.name
    if derived_dir.exists():
        shutil.rmtree(derived_dir)
    derived_dir.mkdir(parents=True, exist_ok=True)

    manifest = read_json(input_dir / "manifest.json")
    packet_files = [str(item) for item in manifest.get("packet_files", [])]
    packet_payloads: list[tuple[str, dict[str, Any]]] = []
    for rel_text in packet_files:
        packet_payloads.append((rel_text, read_json(input_dir / rel_text)))

    rng_seed = int(context_variant.get("seed") or 0)
    rng = __import__("random").Random(rng_seed)

    service_pool: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for _, payload in packet_payloads:
        service = str(payload.get("service") or "")
        for item in payload.get("evidence", []):
            if isinstance(item, dict):
                service_pool[service].append(item)

    for rel_text, payload in packet_payloads:
        updated = dict(payload)
        evidence = [
            dict(item)
            for item in payload.get("evidence", [])
            if isinstance(item, dict)
        ]
        source_file = str(updated.get("source_file") or "")

        if mode == "evidence_limit":
            evidence_limit = int(context_variant.get("evidence_limit") or 4)
            evidence = evidence[:evidence_limit]
        elif mode == "strip_feature_summary":
            updated["feature_summary"] = None
        elif mode == "random_evidence_replace":
            pool = [
                dict(item)
                for item in service_pool.get(str(updated.get("service") or ""), [])
                if isinstance(item, dict)
            ]
            if pool:
                chosen: list[dict[str, Any]] = []
                target_count = max(1, len(evidence))
                for _ in range(target_count):
                    chosen.append(dict(rng.choice(pool)))
                evidence = _rewrite_evidence_for_packet(source_file=source_file, replacement_items=chosen)

        if mode in {"evidence_limit", "random_evidence_replace"}:
            updated["evidence"] = evidence
            updated["rule_summary"] = _rewrite_rule_summary_from_evidence(evidence)

        write_json(derived_dir / rel_text, updated)

    manifest["context_variant"] = context_variant
    write_json(derived_dir / "manifest.json", manifest)
    return derived_dir


def _resolve_model_variant(
    model_variant: dict[str, Any],
    skip_unavailable_models: bool,
) -> tuple[dict[str, Any] | None, list[str]]:
    from diagnosis.stage2_support import resolve_env_value

    env_payload = dict(os.environ)
    warnings: list[str] = []
    resolved = dict(model_variant)
    resolved_env = {}
    unresolved_keys: list[str] = []
    for key, value in dict(model_variant.get("env", {})).items():
        raw_value = str(value)
        resolved_value, ok = resolve_env_value(raw_value, env=os.environ)
        if not ok or resolved_value is None:
            unresolved_keys.append(f"{key}={raw_value}")
            continue
        resolved_env[key] = resolved_value
        env_payload[key] = resolved_value

    if unresolved_keys:
        warning = (
            f"Model variant {model_variant.get('id')} is missing env values for "
            f"{', '.join(unresolved_keys)}"
        )
        if skip_unavailable_models:
            return None, [warning]
        raise RuntimeError(warning)

    resolved["resolved_env"] = resolved_env
    resolved["subprocess_env"] = env_payload
    return resolved, warnings


def _run_command(
    cmd: list[str],
    env: dict[str, str],
    label: str,
) -> tuple[float, str]:
    started = time.perf_counter()
    merged_env = dict(env)
    merged_env.setdefault("PYTHONUNBUFFERED", "1")

    process = subprocess.Popen(
        cmd,
        cwd=PROJECT_ROOT,
        env=merged_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    captured_lines: list[str] = []
    stdout = process.stdout
    if stdout is not None:
        for line in stdout:
            text = line.rstrip()
            captured_lines.append(text)
            if text:
                print(f"[{label}] {text}", flush=True)
        stdout.close()
    return_code = process.wait()
    elapsed = time.perf_counter() - started
    combined_output = "\n".join(captured_lines).strip()
    if return_code != 0:
        message = (
            f"{label} failed with exit code {return_code}\n"
            f"COMBINED OUTPUT:\n{combined_output}"
        )
        raise RuntimeError(message)
    return elapsed, combined_output


def _resolve_worker_setting(
    *,
    explicit_value: int,
    config: dict[str, Any],
    key: str,
) -> int:
    if explicit_value and explicit_value > 0:
        return explicit_value

    parallelism = config.get("parallelism", {})
    if isinstance(parallelism, dict):
        value = parallelism.get(key, 1)
    else:
        value = 1

    try:
        workers = int(value)
    except (TypeError, ValueError):
        workers = 1
    return max(1, workers)


def _score_run(
    dataset_row: dict[str, Any],
    input_dir: Path,
    event_output_path: Path,
) -> dict[str, Any]:
    from diagnosis.stage2_support import flatten_evidence_refs, load_ground_truth, read_json

    baseline_file = dataset_row.get("ground_truth_file")
    ground_truth = load_ground_truth(
        dataset_id=str(dataset_row.get("dataset_id") or ""),
        dataset_source=str(dataset_row.get("source") or ""),
        input_dir=input_dir,
        baseline_file=Path(str(baseline_file)).resolve() if baseline_file else None,
    )
    payload = read_json(event_output_path)
    llm = payload.get("llm", {})
    llm_output = llm.get("llm_output", {}) if isinstance(llm, dict) else {}
    event_diag = (
        llm_output.get("event_diagnosis", {}) if isinstance(llm_output, dict) else {}
    )
    if not isinstance(event_diag, dict):
        event_diag = {}
    final_diag = event_diag.get("final_diagnosis", {})
    if not isinstance(final_diag, dict):
        final_diag = {}

    predicted_host = str(event_diag.get("primary_failed_host") or "")
    predicted_category = str(final_diag.get("root_cause_category") or "")
    expected_host = str(ground_truth.get("expected_primary_failed_host") or "")
    expected_category = str(ground_truth.get("expected_root_cause_category") or "")
    evidence_refs = flatten_evidence_refs(payload)
    return {
        "predicted_primary_failed_host": predicted_host,
        "predicted_root_cause_category": predicted_category,
        "expected_primary_failed_host": expected_host,
        "expected_root_cause_category": expected_category,
        "primary_failed_host_match": bool(predicted_host and predicted_host == expected_host),
        "root_cause_category_match": bool(
            predicted_category and predicted_category == expected_category
        ),
        "evidence_refs": evidence_refs,
        "ground_truth_mode": ground_truth.get("mode"),
        "manual_ground_truth": ground_truth.get("manual_ground_truth", {}),
    }


def _aggregate_suite_results(results: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in results:
        key = (
            str(item.get("dataset_id") or ""),
            str(item.get("model_variant_id") or ""),
            str(item.get("context_variant_id") or ""),
        )
        grouped[key].append(item)

    grouped_rows: list[dict[str, Any]] = []
    for (dataset_id, model_id, context_id), rows in sorted(grouped.items()):
        host_counter = Counter(
            str(item.get("score", {}).get("predicted_primary_failed_host") or "")
            for item in rows
        )
        category_counter = Counter(
            str(item.get("score", {}).get("predicted_root_cause_category") or "")
            for item in rows
        )
        ref_sets = [
            set(item.get("score", {}).get("evidence_refs", []))
            for item in rows
            if item.get("score")
        ]
        evidence_overlap = 1.0
        if ref_sets:
            base = ref_sets[0]
            overlaps: list[float] = []
            for current in ref_sets:
                union = base | current
                overlaps.append(len(base & current) / len(union) if union else 1.0)
            evidence_overlap = round(sum(overlaps) / len(overlaps), 4)

        grouped_rows.append(
            {
                "dataset_id": dataset_id,
                "model_variant_id": model_id,
                "context_variant_id": context_id,
                "repeat_count": len(rows),
                "primary_failed_host_consistency": round(
                    (host_counter.most_common(1)[0][1] / len(rows)) if rows else 0.0, 4
                ),
                "root_cause_category_consistency": round(
                    (category_counter.most_common(1)[0][1] / len(rows)) if rows else 0.0,
                    4,
                ),
                "evidence_ref_overlap": evidence_overlap,
                "primary_failed_host_accuracy": round(
                    sum(
                        1
                        for item in rows
                        if bool(item.get("score", {}).get("primary_failed_host_match"))
                    )
                    / len(rows),
                    4,
                ),
                "root_cause_category_accuracy": round(
                    sum(
                        1
                        for item in rows
                        if bool(item.get("score", {}).get("root_cause_category_match"))
                    )
                    / len(rows),
                    4,
                ),
                "avg_total_tokens": round(
                    sum(float(item.get("token_usage", {}).get("pipeline_total_tokens") or 0) for item in rows)
                    / len(rows),
                    2,
                ),
                "avg_total_seconds": round(
                    sum(float(item.get("timings", {}).get("total_seconds") or 0) for item in rows)
                    / len(rows),
                    3,
                ),
            }
        )

    aggregate = {
        "run_count": len(results),
        "primary_failed_host_accuracy": round(
            sum(
                1
                for item in results
                if bool(item.get("score", {}).get("primary_failed_host_match"))
            )
            / len(results),
            4,
        )
        if results
        else 0.0,
        "root_cause_category_accuracy": round(
            sum(
                1
                for item in results
                if bool(item.get("score", {}).get("root_cause_category_match"))
            )
            / len(results),
            4,
        )
        if results
        else 0.0,
        "avg_total_tokens": round(
            sum(float(item.get("token_usage", {}).get("pipeline_total_tokens") or 0) for item in results)
            / len(results),
            2,
        )
        if results
        else 0.0,
        "avg_total_seconds": round(
            sum(float(item.get("timings", {}).get("total_seconds") or 0) for item in results)
            / len(results),
            3,
        )
        if results
        else 0.0,
    }
    return {"aggregate": aggregate, "groups": grouped_rows}


def _render_summary_markdown(
    suite_id: str,
    dry_run: bool,
    warnings: list[str],
    aggregate: dict[str, Any],
    grouped_rows: list[dict[str, Any]],
) -> str:
    lines = [f"# {suite_id}", ""]
    lines.append(f"- generated_at: {datetime.now().isoformat(timespec='seconds')}")
    lines.append(f"- dry_run: {str(dry_run).lower()}")
    lines.append(f"- run_count: {aggregate.get('run_count', 0)}")
    lines.append(
        f"- primary_failed_host_accuracy: {aggregate.get('primary_failed_host_accuracy', 0.0)}"
    )
    lines.append(
        f"- root_cause_category_accuracy: {aggregate.get('root_cause_category_accuracy', 0.0)}"
    )
    lines.append(f"- avg_total_tokens: {aggregate.get('avg_total_tokens', 0.0)}")
    lines.append(f"- avg_total_seconds: {aggregate.get('avg_total_seconds', 0.0)}")
    lines.append("")
    if warnings:
        lines.append("## Warnings")
        for item in warnings:
            lines.append(f"- {item}")
        lines.append("")

    if grouped_rows:
        lines.append("## Grouped Results")
        lines.append(
            "| dataset | model | context | repeats | host_acc | category_acc | host_consistency | category_consistency | evidence_overlap | avg_tokens | avg_seconds |"
        )
        lines.append(
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
        )
        for row in grouped_rows:
            lines.append(
                "| {dataset_id} | {model_variant_id} | {context_variant_id} | {repeat_count} | "
                "{primary_failed_host_accuracy} | {root_cause_category_accuracy} | "
                "{primary_failed_host_consistency} | {root_cause_category_consistency} | "
                "{evidence_ref_overlap} | {avg_total_tokens} | {avg_total_seconds} |".format(
                    **row
                )
            )
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def main() -> int:
    from diagnosis.stage2_support import read_json, write_json

    args = build_parser().parse_args()
    config_path = Path(args.config).resolve()
    if not config_path.exists():
        raise SystemExit(f"Config file not found: {config_path}")

    config = read_json(config_path)
    suite_id = str(config.get("suite_id") or config_path.stem)
    output_root = (PROJECT_ROOT / str(config.get("output_dir") or "experiments/output/stage2")).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    digest_workers = _resolve_worker_setting(
        explicit_value=args.digest_workers,
        config=config,
        key="digest_workers",
    )
    device_workers = _resolve_worker_setting(
        explicit_value=args.device_workers,
        config=config,
        key="device_workers",
    )

    warnings: list[str] = []
    resolved_models: list[dict[str, Any]] = []
    skip_unavailable_models = args.skip_unavailable_models or not args.fail_on_unavailable_models
    for model_variant in config.get("model_variants", []):
        resolved, model_warnings = _resolve_model_variant(
            model_variant=model_variant,
            skip_unavailable_models=skip_unavailable_models,
        )
        warnings.extend(model_warnings)
        if resolved is not None:
            resolved_models.append(resolved)

    if not resolved_models:
        raise SystemExit("No available model variants after environment resolution.")

    datasets = config.get("datasets", [])
    context_variants = config.get("context_variants", [])
    repeat_count = int(config.get("repeat_count") or 1)
    plan_rows: list[dict[str, Any]] = []
    run_results: list[dict[str, Any]] = []

    for dataset_row in datasets:
        input_dir = Path(str(dataset_row.get("input_dir") or "")).resolve()
        if not input_dir.exists():
            raise SystemExit(f"Dataset input dir not found: {input_dir}")

        for model_variant in resolved_models:
            for context_variant in context_variants:
                for repeat_index in range(1, repeat_count + 1):
                    run_id = (
                        f"{dataset_row.get('dataset_id')}__{model_variant.get('id')}__"
                        f"{context_variant.get('id')}__r{repeat_index:02d}"
                    )
                    run_dir = output_root / run_id
                    plan_rows.append(
                        {
                            "run_id": run_id,
                            "dataset_id": dataset_row.get("dataset_id"),
                            "dataset_source": dataset_row.get("source"),
                            "input_dir": input_dir.as_posix(),
                            "model_variant_id": model_variant.get("id"),
                            "context_variant_id": context_variant.get("id"),
                            "repeat_index": repeat_index,
                            "digest_workers": digest_workers,
                            "device_workers": device_workers,
                            "run_dir": run_dir.as_posix(),
                        }
                    )

                    if args.dry_run:
                        continue

                    if run_dir.exists():
                        shutil.rmtree(run_dir)
                    run_dir.mkdir(parents=True, exist_ok=True)

                    derived_input_dir = _materialize_context_variant(
                        input_dir=input_dir,
                        context_variant=context_variant,
                        run_dir=run_dir,
                    )
                    env = dict(model_variant.get("subprocess_env", os.environ))

                    digest_output_root = run_dir / "digest"
                    device_output_root = run_dir / "device-analysis"
                    event_output_root = run_dir / "event-diagnosis"

                    digest_cmd = [
                        sys.executable,
                        "-u",
                        str(PROJECT_ROOT / "scripts/run_llm_summary.py"),
                        "--input-dir",
                        derived_input_dir.as_posix(),
                        "--output-dir",
                        digest_output_root.as_posix(),
                        "--model",
                        str(model_variant.get("model") or ""),
                        "--workers",
                        str(digest_workers),
                    ]
                    device_cmd = [
                        sys.executable,
                        "-u",
                        str(PROJECT_ROOT / "scripts/run_device_analysis.py"),
                        "--digest-dir",
                        (digest_output_root / derived_input_dir.name).as_posix(),
                        "--output-dir",
                        device_output_root.as_posix(),
                        "--model",
                        str(model_variant.get("model") or ""),
                        "--workers",
                        str(device_workers),
                    ]
                    event_cmd = [
                        sys.executable,
                        "-u",
                        str(PROJECT_ROOT / "scripts/run_event_diagnosis.py"),
                        "--device-analysis-dir",
                        (device_output_root / derived_input_dir.name).as_posix(),
                        "--output-dir",
                        event_output_root.as_posix(),
                        "--model",
                        str(model_variant.get("model") or ""),
                    ]

                    gpu_before = _capture_gpu_memory_mb()
                    digest_seconds, digest_log = _run_command(
                        cmd=digest_cmd,
                        env=env,
                        label=f"{run_id}: digest",
                    )
                    device_seconds, device_log = _run_command(
                        cmd=device_cmd,
                        env=env,
                        label=f"{run_id}: device-analysis",
                    )
                    event_seconds, event_log = _run_command(
                        cmd=event_cmd,
                        env=env,
                        label=f"{run_id}: event-diagnosis",
                    )
                    gpu_after = _capture_gpu_memory_mb()

                    digest_report = read_json(
                        digest_output_root / derived_input_dir.name / "run_report.json"
                    )
                    device_report = read_json(
                        device_output_root / derived_input_dir.name / "run_report.json"
                    )
                    event_report = read_json(
                        event_output_root / derived_input_dir.name / "run_report.json"
                    )
                    event_payload_path = (
                        event_output_root / derived_input_dir.name / "event_diagnosis.json"
                    )
                    score = _score_run(
                        dataset_row=dataset_row,
                        input_dir=derived_input_dir,
                        event_output_path=event_payload_path,
                    )

                    digest_tokens = sum(
                        int((item.get("usage") or {}).get("total_tokens") or 0)
                        for item in digest_report.get("outputs", [])
                    )
                    device_tokens = sum(
                        int((item.get("usage") or {}).get("total_tokens") or 0)
                        for item in device_report.get("outputs", [])
                    )
                    event_tokens = int(
                        (event_report.get("usage") or {}).get("total_tokens") or 0
                    )
                    run_results.append(
                        {
                            "run_id": run_id,
                            "dataset_id": dataset_row.get("dataset_id"),
                            "dataset_source": dataset_row.get("source"),
                            "model_variant_id": model_variant.get("id"),
                            "context_variant_id": context_variant.get("id"),
                            "repeat_index": repeat_index,
                            "input_dir": derived_input_dir.as_posix(),
                            "run_dir": run_dir.as_posix(),
                            "parallelism": {
                                "digest_workers": digest_workers,
                                "device_workers": device_workers,
                            },
                            "logs": {
                                "digest": digest_log,
                                "device_analysis": device_log,
                                "event_diagnosis": event_log,
                            },
                            "timings": {
                                "digest_seconds": round(digest_seconds, 3),
                                "device_analysis_seconds": round(device_seconds, 3),
                                "event_diagnosis_seconds": round(event_seconds, 3),
                                "total_seconds": round(
                                    digest_seconds + device_seconds + event_seconds, 3
                                ),
                            },
                            "token_usage": {
                                "digest_total_tokens": digest_tokens,
                                "device_total_tokens": device_tokens,
                                "event_total_tokens": event_tokens,
                                "pipeline_total_tokens": digest_tokens
                                + device_tokens
                                + event_tokens,
                            },
                            "gpu_memory_mb": {
                                "before": gpu_before,
                                "after": gpu_after,
                            },
                            "score": score,
                        }
                    )
                    print(
                        f"[run] {run_id} host_match={score['primary_failed_host_match']} "
                        f"category_match={score['root_cause_category_match']}"
                    )

    plan_payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "suite_id": suite_id,
        "config_file": config_path.as_posix(),
        "dry_run": args.dry_run,
        "warnings": warnings,
        "parallelism": {
            "digest_workers": digest_workers,
            "device_workers": device_workers,
        },
        "planned_runs": plan_rows,
    }
    write_json(output_root / "run_plan.json", plan_payload)

    aggregate_payload = _aggregate_suite_results(run_results)
    summary_payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "suite_id": suite_id,
        "config_file": config_path.as_posix(),
        "dry_run": args.dry_run,
        "warnings": warnings,
        "parallelism": {
            "digest_workers": digest_workers,
            "device_workers": device_workers,
        },
        "planned_run_count": len(plan_rows),
        "completed_run_count": len(run_results),
        "aggregate": aggregate_payload["aggregate"],
        "grouped_results": aggregate_payload["groups"],
        "runs": run_results,
    }
    write_json(output_root / "suite_summary.json", summary_payload)
    summary_md = _render_summary_markdown(
        suite_id=suite_id,
        dry_run=args.dry_run,
        warnings=warnings,
        aggregate=aggregate_payload["aggregate"],
        grouped_rows=aggregate_payload["groups"],
    )
    (output_root / "suite_summary.md").write_text(summary_md, encoding="utf-8")

    print(f"Plan: {output_root / 'run_plan.json'}")
    print(f"Summary: {output_root / 'suite_summary.json'}")
    if warnings:
        print("Warnings:")
        for item in warnings:
            print(f"- {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
