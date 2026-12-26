#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run DeepSeek/OpenAI-compatible LLM digest generation (service mode)."
    )
    parser.add_argument(
        "--input-dir",
        required=True,
        help="Event LLM input directory, e.g. experiments/output/input-build/<event_id>",
    )
    parser.add_argument(
        "--output-dir",
        default="experiments/output/digest",
        help="Output directory for LLM digest results.",
    )
    parser.add_argument(
        "--host-ip",
        default="",
        help="Only run one host (optional).",
    )
    parser.add_argument(
        "--limit-files",
        type=int,
        default=0,
        help="Max number of service input files to process (0 means all files).",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.1,
        help="LLM temperature.",
    )
    parser.add_argument(
        "--model",
        default="",
        help="Override model name (default uses DEEPSEEK_MODEL).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Max concurrent digest API calls. 1 means serial execution.",
    )
    return parser


def main() -> int:
    from diagnosis.llm_summarizer import (
        LlmRunConfig,
        call_service_digest,
        read_json,
        write_json,
    )
    from diagnosis.openai_config import load_deepseek_config
    from diagnosis.parallel_utils import normalize_worker_count

    args = build_parser().parse_args()

    input_dir = Path(args.input_dir).resolve()
    output_root = Path(args.output_dir).resolve()
    output_dir = output_root / input_dir.name
    manifest_path = input_dir / "manifest.json"

    if not input_dir.exists() or not input_dir.is_dir():
        raise SystemExit(f"Invalid --input-dir: {input_dir}")
    if not manifest_path.exists():
        raise SystemExit(f"Manifest not found: {manifest_path}")

    deepseek_cfg = load_deepseek_config()
    run_cfg = LlmRunConfig(
        model=args.model.strip() or deepseek_cfg.model,
        temperature=args.temperature,
    )

    manifest = read_json(manifest_path)
    packet_files: list[str] = manifest.get("packet_files", [])
    if args.host_ip.strip():
        packet_files = [
            p for p in packet_files if p.startswith(f"{args.host_ip.strip()}/")
        ]
    if args.limit_files > 0:
        packet_files = packet_files[: args.limit_files]

    if not packet_files:
        raise SystemExit("No service input files selected for digest generation.")

    def service_digest_path(service_rel: Path) -> Path:
        name = service_rel.name
        if name.endswith(".input.json"):
            new_name = name[: -len(".input.json")] + ".digest.json"
            return service_rel.with_name(new_name)
        return service_rel.with_suffix(".digest.json")

    total = len(packet_files)
    effective_workers = normalize_worker_count(args.workers, total)
    print(
        f"Selected files: {total} (requested_workers={args.workers}, effective_workers={effective_workers})",
        flush=True,
    )

    def process_packet(index: int, rel_text: str) -> dict:
        rel = Path(rel_text)
        service_path = input_dir / rel
        try:
            service_packet = read_json(service_path)

            started = time.perf_counter()
            llm_result = call_service_digest(
                service_packet=service_packet,
                run_cfg=run_cfg,
            )
            elapsed = time.perf_counter() - started

            out_path = output_dir / service_digest_path(rel)
            payload = {
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "input_dir": input_dir.as_posix(),
                "service_input_file": rel.as_posix(),
                "llm": llm_result,
            }
            write_json(out_path, payload)
        except Exception as exc:
            raise RuntimeError(f"Digest failed for {rel.as_posix()}: {exc}") from exc

        return {
            "index": index,
            "type": "service",
            "service_input_file": rel.as_posix(),
            "digest_file": out_path.relative_to(output_dir).as_posix(),
            "usage": llm_result.get("usage", {}),
            "elapsed_seconds": round(elapsed, 3),
        }

    outputs_by_index: dict[int, dict] = {}
    future_map = {}
    with ThreadPoolExecutor(max_workers=effective_workers) as executor:
        for index, rel_text in enumerate(packet_files, start=1):
            future = executor.submit(process_packet, index, rel_text)
            future_map[future] = rel_text

        completed = 0
        try:
            for future in as_completed(future_map):
                result = future.result()
                completed += 1
                outputs_by_index[int(result["index"])] = result
                print(
                    f"[{completed}/{total}] Digested: {result['service_input_file']} "
                    f"({float(result['elapsed_seconds']):.2f}s)",
                    flush=True,
                )
        except Exception:
            for pending in future_map:
                pending.cancel()
            raise

    outputs = [
        {
            "type": item["type"],
            "service_input_file": item["service_input_file"],
            "digest_file": item["digest_file"],
            "usage": item["usage"],
            "elapsed_seconds": item["elapsed_seconds"],
        }
        for _, item in sorted(outputs_by_index.items())
    ]

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "input_dir": input_dir.as_posix(),
        "output_dir": output_dir.as_posix(),
        "model": run_cfg.model,
        "temperature": run_cfg.temperature,
        "requested_workers": args.workers,
        "effective_workers": effective_workers,
        "processed_files": len(outputs),
        "outputs": outputs,
    }
    write_json(output_dir / "run_report.json", report)

    print(f"Model: {run_cfg.model}", flush=True)
    print(f"Processed files: {len(outputs)}", flush=True)
    print(f"Report: {output_dir / 'run_report.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
