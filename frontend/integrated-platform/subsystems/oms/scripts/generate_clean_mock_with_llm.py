#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

from openai import OpenAI

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


class CaseGenerationError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        usage: dict[str, int],
        elapsed_seconds: float,
        debug_dir: str,
    ) -> None:
        super().__init__(message)
        self.usage = usage
        self.elapsed_seconds = elapsed_seconds
        self.debug_dir = debug_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate clean mock service-input cases with an OpenAI-compatible LLM."
    )
    parser.add_argument(
        "--spec-dir",
        default="data/mock/specs",
        help="Directory containing mock spec JSON files.",
    )
    parser.add_argument(
        "--prompt-root",
        default="data/mock/prompts",
        help="Directory containing per-case prompt packs.",
    )
    parser.add_argument(
        "--service-input-root",
        default="data/mock/service-inputs",
        help="Directory where clean mock service-input trees are written.",
    )
    parser.add_argument(
        "--report",
        default="data/mock/clean_llm_generation_report.json",
        help="Output JSON report path for this LLM generation run.",
    )
    parser.add_argument(
        "--case-id",
        action="append",
        default=[],
        help="Only generate the specified clean case_id. Can be repeated.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Max concurrent clean-case API calls. 1 means serial execution.",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.3,
        help="LLM temperature for clean mock generation.",
    )
    parser.add_argument(
        "--model",
        default="",
        help="Override model name (default uses DEEPSEEK_MODEL).",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=4800,
        help="Max completion tokens per clean case generation request.",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=3,
        help="Max validation-retry attempts per clean case.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing clean case directories.",
    )
    parser.add_argument(
        "--debug-dir",
        default="data/mock/clean-llm-debug",
        help="Directory for saving raw failed responses and retry diagnostics.",
    )
    parser.add_argument(
        "--few-shot-limit",
        type=int,
        default=4,
        help="Max number of few-shot examples to include in each clean generation prompt.",
    )
    return parser


def _build_messages(
    prompt_payload: dict[str, Any],
    validation_errors: list[str] | None = None,
    few_shot_limit: int = 4,
) -> list[dict[str, str]]:
    system_prompt = str(prompt_payload.get("system_prompt") or "").strip()
    user_payload = dict(prompt_payload.get("user_payload") or {})
    few_shot_examples = user_payload.get("few_shot_examples", [])
    if isinstance(few_shot_examples, list) and few_shot_limit > 0:
        user_payload["few_shot_examples"] = few_shot_examples[:few_shot_limit]
    user_payload["generation_constraints"] = {
        "target_packet_count": len(user_payload.get("required_packet_plan", [])),
        "target_evidence_per_packet": 2,
        "max_evidence_per_packet": 3,
        "messages_must_be_single_line": True,
        "avoid_unescaped_double_quotes_in_message": True,
        "return_only_json": True,
    }
    if validation_errors:
        user_payload["previous_validation_errors"] = validation_errors
        user_payload["retry_instruction"] = (
            "You must fix every listed validation error while preserving the same case_id and root cause."
        )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False, indent=2)},
    ]


def _call_clean_case_generation(
    *,
    client: OpenAI,
    model: str,
    prompt_payload: dict[str, Any],
    temperature: float,
    max_tokens: int,
    validation_errors: list[str] | None = None,
    few_shot_limit: int = 4,
) -> dict[str, Any]:
    messages = _build_messages(
        prompt_payload=prompt_payload,
        validation_errors=validation_errors,
        few_shot_limit=few_shot_limit,
    )
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
        response_format={"type": "json_object"},
    )
    content = (response.choices[0].message.content or "").strip()

    return {
        "raw_content": content,
        "usage": {
            "prompt_tokens": getattr(response.usage, "prompt_tokens", None),
            "completion_tokens": getattr(response.usage, "completion_tokens", None),
            "total_tokens": getattr(response.usage, "total_tokens", None),
        },
    }


def _try_parse_json_payload(raw_content: str) -> tuple[dict[str, Any] | None, str | None]:
    candidate = raw_content.strip()
    if candidate.startswith("```"):
        candidate = candidate.removeprefix("```json").removeprefix("```JSON")
        candidate = candidate.removeprefix("```").removesuffix("```").strip()

    candidates = [candidate]
    first_brace = candidate.find("{")
    last_brace = candidate.rfind("}")
    if 0 <= first_brace < last_brace:
        sliced = candidate[first_brace : last_brace + 1]
        if sliced != candidate:
            candidates.append(sliced)

    last_error = None
    for item in candidates:
        try:
            return json.loads(item), None
        except json.JSONDecodeError as exc:
            last_error = str(exc)
    return None, last_error or "Unknown JSON parse failure"


def _attempt_temperature(base_temperature: float, attempt_index: int) -> float:
    if attempt_index <= 1:
        return base_temperature
    if attempt_index == 2:
        return min(base_temperature, 0.1)
    return 0.0


def _write_debug_attempt(
    *,
    debug_dir: Path,
    case_id: str,
    attempt_index: int,
    raw_content: str,
    meta: dict[str, Any],
) -> None:
    debug_case_dir = debug_dir / case_id
    debug_case_dir.mkdir(parents=True, exist_ok=True)
    (debug_case_dir / f"attempt_{attempt_index:02d}_raw.txt").write_text(
        raw_content,
        encoding="utf-8",
    )
    (debug_case_dir / f"attempt_{attempt_index:02d}_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_case_payload(case_root: Path, payload: dict[str, Any]) -> None:
    from diagnosis.stage2_support import write_json

    write_json(case_root / "manifest.json", payload["manifest"])
    for item in payload.get("packets", []):
        write_json(case_root / str(item["path"]), item["payload"])


def main() -> int:
    from diagnosis.openai_config import load_deepseek_config
    from diagnosis.parallel_utils import normalize_worker_count
    from diagnosis.stage2_support import (
        build_case_payload_from_llm_output,
        read_json,
        validate_mock_case,
        write_json,
    )

    args = build_parser().parse_args()
    deepseek_cfg = load_deepseek_config()
    model_name = args.model.strip() or deepseek_cfg.model
    spec_dir = (PROJECT_ROOT / args.spec_dir).resolve()
    prompt_root = (PROJECT_ROOT / args.prompt_root).resolve()
    service_input_root = (PROJECT_ROOT / args.service_input_root).resolve()
    report_path = (PROJECT_ROOT / args.report).resolve()
    debug_dir = (PROJECT_ROOT / args.debug_dir).resolve()

    selected_case_ids = {item.strip() for item in args.case_id if item.strip()}
    spec_paths = sorted(spec_dir.glob("clean_*.json"), key=lambda path: path.name)
    if not spec_paths:
        raise SystemExit(f"No clean spec files found under {spec_dir}")

    selected_specs: list[dict[str, Any]] = []
    for spec_path in spec_paths:
        spec = read_json(spec_path)
        case_id = str(spec.get("case_id") or spec_path.stem)
        if selected_case_ids and case_id not in selected_case_ids:
            continue
        selected_specs.append(spec)

    if selected_case_ids:
        found_ids = {str(spec.get("case_id") or "") for spec in selected_specs}
        missing_ids = sorted(selected_case_ids - found_ids)
        if missing_ids:
            raise SystemExit(f"Requested case_id values not found in clean specs: {missing_ids}")

    if not selected_specs:
        raise SystemExit("No clean specs selected for LLM generation.")

    effective_workers = normalize_worker_count(args.workers, len(selected_specs))
    service_input_root.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    debug_dir.mkdir(parents=True, exist_ok=True)
    print(
        f"Selected clean cases: {len(selected_specs)} "
        f"(requested_workers={args.workers}, effective_workers={effective_workers})",
        flush=True,
    )
    print(
        f"Model: {model_name}, temperature={args.temperature}, max_attempts={args.max_attempts}, "
        f"few_shot_limit={args.few_shot_limit}",
        flush=True,
    )

    def process_case(spec: dict[str, Any]) -> dict[str, Any]:
        case_id = str(spec.get("case_id") or "")
        prompt_path = prompt_root / f"{case_id}.json"
        case_root = service_input_root / case_id
        temp_root = service_input_root / f".tmp_{case_id}"

        if case_root.exists() and not args.force:
            manifest = read_json(case_root / "manifest.json")
            return {
                "case_id": case_id,
                "status": "skipped_existing",
                "attempt_count": 0,
                "packet_count": len(manifest.get("packet_files", [])),
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "elapsed_seconds": 0.0,
            }

        if not prompt_path.exists():
            raise RuntimeError(f"Prompt pack missing for {case_id}: {prompt_path}")

        prompt_payload = read_json(prompt_path)
        client = OpenAI(api_key=deepseek_cfg.api_key, base_url=deepseek_cfg.base_url)
        previous_errors: list[str] = []
        aggregated_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        started = time.perf_counter()
        debug_case_dir = debug_dir / case_id
        if debug_case_dir.exists():
            shutil.rmtree(debug_case_dir)

        for attempt_index in range(1, args.max_attempts + 1):
            attempt_temperature = _attempt_temperature(args.temperature, attempt_index)
            print(
                f"[{case_id}] attempt {attempt_index}/{args.max_attempts}: "
                f"requesting LLM draft (temperature={attempt_temperature})",
                flush=True,
            )
            llm_result = _call_clean_case_generation(
                client=client,
                model=model_name,
                prompt_payload=prompt_payload,
                temperature=attempt_temperature,
                max_tokens=args.max_tokens,
                validation_errors=previous_errors or None,
                few_shot_limit=args.few_shot_limit,
            )
            for key in aggregated_usage:
                aggregated_usage[key] += int((llm_result.get("usage") or {}).get(key) or 0)

            raw_content = str(llm_result.get("raw_content") or "")
            parsed_output, parse_error = _try_parse_json_payload(raw_content)
            if parsed_output is None:
                _write_debug_attempt(
                    debug_dir=debug_dir,
                    case_id=case_id,
                    attempt_index=attempt_index,
                    raw_content=raw_content,
                    meta={
                        "case_id": case_id,
                        "attempt_index": attempt_index,
                        "stage": "json_parse",
                        "error": parse_error,
                        "usage": llm_result.get("usage", {}),
                        "temperature": attempt_temperature,
                        "few_shot_limit": args.few_shot_limit,
                    },
                )
                previous_errors = [
                    f"Previous response was not valid JSON: {parse_error}",
                    "Return a strictly valid JSON object only.",
                    "Keep every message field to a single line and avoid raw double quotes inside messages.",
                ]
                print(
                    f"[{case_id}] attempt {attempt_index} JSON parse failed: {parse_error}",
                    flush=True,
                )
                continue

            case_payload = build_case_payload_from_llm_output(
                spec=spec,
                llm_output=parsed_output,
            )

            if temp_root.exists():
                shutil.rmtree(temp_root)
            _write_case_payload(temp_root, case_payload)
            validation_errors = validate_mock_case(
                spec=spec,
                case_root=temp_root,
                prompt_path=prompt_path,
            )
            if not validation_errors:
                if case_root.exists():
                    shutil.rmtree(case_root)
                temp_root.rename(case_root)
                elapsed = time.perf_counter() - started
                packet_count = len(case_payload["manifest"].get("packet_files", []))
                if debug_case_dir.exists():
                    shutil.rmtree(debug_case_dir)
                return {
                    "case_id": case_id,
                    "status": "generated",
                    "attempt_count": attempt_index,
                    "packet_count": packet_count,
                    "usage": aggregated_usage,
                    "elapsed_seconds": round(elapsed, 3),
                }

            shutil.rmtree(temp_root, ignore_errors=True)
            previous_errors = validation_errors
            _write_debug_attempt(
                debug_dir=debug_dir,
                case_id=case_id,
                attempt_index=attempt_index,
                raw_content=raw_content,
                meta={
                    "case_id": case_id,
                    "attempt_index": attempt_index,
                    "stage": "validation",
                    "errors": validation_errors,
                    "usage": llm_result.get("usage", {}),
                    "temperature": attempt_temperature,
                    "few_shot_limit": args.few_shot_limit,
                },
            )
            print(
                f"[{case_id}] attempt {attempt_index} validation failed with "
                f"{len(validation_errors)} error(s)",
                flush=True,
            )

        elapsed = time.perf_counter() - started
        raise CaseGenerationError(
            f"{case_id} failed after {args.max_attempts} attempts. "
            f"Last errors: {previous_errors}. "
            f"Debug artifacts: {debug_case_dir}",
            usage=aggregated_usage,
            elapsed_seconds=round(elapsed, 3),
            debug_dir=debug_case_dir.as_posix(),
        )

    results_by_case: dict[str, dict[str, Any]] = {}
    future_map = {}
    failures: list[str] = []
    failure_details: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=effective_workers) as executor:
        for spec in selected_specs:
            future = executor.submit(process_case, spec)
            future_map[future] = str(spec.get("case_id") or "")

        completed = 0
        for future in as_completed(future_map):
            case_id = future_map[future]
            try:
                result = future.result()
                completed += 1
                results_by_case[case_id] = result
                print(
                    f"[{completed}/{len(selected_specs)}] clean case ready: {case_id} "
                    f"(status={result['status']}, attempts={result['attempt_count']}, "
                    f"packets={result['packet_count']}, {float(result['elapsed_seconds']):.2f}s)",
                    flush=True,
                )
            except Exception as exc:
                failures.append(f"{case_id}: {exc}")
                if isinstance(exc, CaseGenerationError):
                    failure_details.append(
                        {
                            "case_id": case_id,
                            "error": str(exc),
                            "usage": exc.usage,
                            "elapsed_seconds": exc.elapsed_seconds,
                            "debug_dir": exc.debug_dir,
                        }
                    )
                else:
                    failure_details.append(
                        {
                            "case_id": case_id,
                            "error": str(exc),
                            "usage": {
                                "prompt_tokens": 0,
                                "completion_tokens": 0,
                                "total_tokens": 0,
                            },
                            "elapsed_seconds": 0.0,
                            "debug_dir": str(debug_dir / case_id),
                        }
                    )
                print(f"[error] {case_id}: {exc}", flush=True)

    ordered_results = [
        results_by_case[case_id]
        for case_id in sorted(results_by_case.keys())
    ]
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "model": model_name,
        "temperature": args.temperature,
        "requested_workers": args.workers,
        "effective_workers": effective_workers,
        "max_attempts": args.max_attempts,
        "few_shot_limit": args.few_shot_limit,
        "case_count": len(selected_specs),
        "completed_case_count": len(ordered_results),
        "failed_case_count": len(failures),
        "debug_dir": debug_dir.as_posix(),
        "total_tokens": {
            "prompt_tokens": sum(
                int((item.get("usage") or {}).get("prompt_tokens") or 0)
                for item in ordered_results
            )
            + sum(
                int((item.get("usage") or {}).get("prompt_tokens") or 0)
                for item in failure_details
            ),
            "completion_tokens": sum(
                int((item.get("usage") or {}).get("completion_tokens") or 0)
                for item in ordered_results
            )
            + sum(
                int((item.get("usage") or {}).get("completion_tokens") or 0)
                for item in failure_details
            ),
            "total_tokens": sum(
                int((item.get("usage") or {}).get("total_tokens") or 0)
                for item in ordered_results
            )
            + sum(
                int((item.get("usage") or {}).get("total_tokens") or 0)
                for item in failure_details
            ),
        },
        "results": ordered_results,
        "failures": failures,
        "failure_details": failure_details,
    }
    write_json(report_path, report)
    print(f"Report: {report_path}", flush=True)
    if failures:
        print(f"Clean mock generation failed for {len(failures)} case(s).", flush=True)
        return 1
    print("Clean mock generation completed successfully.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
