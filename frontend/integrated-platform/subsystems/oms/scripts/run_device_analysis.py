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
        description="Run DeepSeek/OpenAI-compatible single-device anomaly analysis from service digests."
    )
    parser.add_argument(
        "--digest-dir",
        required=True,
        help="Digest directory, e.g. experiments/output/digest/<digest_group>",
    )
    parser.add_argument(
        "--output-dir",
        default="experiments/output/device-analysis",
        help="Output root directory for device analysis reports.",
    )
    parser.add_argument(
        "--host-ip",
        default="",
        help="Only analyze one host (optional).",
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
        help="Max concurrent host-level analysis API calls. 1 means serial execution.",
    )
    return parser


def host_from_digest_relpath(rel: Path) -> str:
    if len(rel.parts) < 2:
        return "unknown_host"
    return rel.parts[0]


def service_from_digest_relpath(rel: Path) -> str:
    if len(rel.parts) < 3:
        return "unknown_service"
    return rel.parts[1]


def main() -> int:
    from diagnosis.device_analyzer import (
        DeviceAnalysisRunConfig,
        call_device_analysis,
        read_json,
        write_json,
    )
    from diagnosis.openai_config import load_deepseek_config
    from diagnosis.parallel_utils import normalize_worker_count

    args = build_parser().parse_args()

    digest_dir = Path(args.digest_dir).resolve()
    digest_group = digest_dir.name
    output_root = Path(args.output_dir).resolve()
    output_dir = output_root / digest_group
    run_report_path = digest_dir / "run_report.json"

    if not digest_dir.exists() or not digest_dir.is_dir():
        raise SystemExit(f"Invalid --digest-dir: {digest_dir}")
    if not run_report_path.exists():
        raise SystemExit(f"Digest run_report not found: {run_report_path}")

    digest_run_report = read_json(run_report_path)
    outputs = digest_run_report.get("outputs", [])
    if not isinstance(outputs, list) or not outputs:
        raise SystemExit("No digest outputs found in run_report.json")

    grouped: dict[str, list[dict]] = {}
    for item in outputs:
        digest_rel_text = str(item.get("digest_file") or "")
        if not digest_rel_text:
            continue

        digest_rel = Path(digest_rel_text)
        host_ip = host_from_digest_relpath(digest_rel)
        if args.host_ip.strip() and host_ip != args.host_ip.strip():
            continue

        digest_path = digest_dir / digest_rel
        if not digest_path.exists():
            continue

        payload = read_json(digest_path)
        llm = payload.get("llm", {})
        llm_output = llm.get("llm_output", {})
        digest = llm_output.get("digest", {})
        if not isinstance(digest, dict):
            continue

        grouped.setdefault(host_ip, []).append(
            {
                "service": service_from_digest_relpath(digest_rel),
                "digest_file": digest_rel.as_posix(),
                "service_input_file": payload.get("service_input_file"),
                "digest": digest,
            }
        )

    if not grouped:
        raise SystemExit("No host-level digest groups selected for device analysis.")

    deepseek_cfg = load_deepseek_config()
    run_cfg = DeviceAnalysisRunConfig(
        model=args.model.strip() or deepseek_cfg.model,
        temperature=args.temperature,
    )

    hosts = sorted(grouped.keys())
    total_hosts = len(hosts)
    effective_workers = normalize_worker_count(args.workers, total_hosts)
    print(
        f"Selected hosts: {total_hosts} (requested_workers={args.workers}, effective_workers={effective_workers})",
        flush=True,
    )

    def process_host(host_ip: str) -> dict:
        service_digests = sorted(
            grouped[host_ip],
            key=lambda x: (
                str(x.get("service") or ""),
                str(x.get("digest_file") or ""),
            ),
        )

        try:
            started = time.perf_counter()
            llm_result = call_device_analysis(
                host_ip=host_ip,
                service_digests=service_digests,
                run_cfg=run_cfg,
            )
            elapsed = time.perf_counter() - started

            host_output_path = output_dir / host_ip / "device_analysis.json"
            payload = {
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "host_ip": host_ip,
                "digest_dir": digest_dir.as_posix(),
                "service_digest_count": len(service_digests),
                "llm": llm_result,
            }
            write_json(host_output_path, payload)
        except Exception as exc:
            raise RuntimeError(
                f"Device analysis failed for {host_ip}: {exc}"
            ) from exc

        return {
            "host_ip": host_ip,
            "service_digest_count": len(service_digests),
            "analysis_file": host_output_path.relative_to(output_dir).as_posix(),
            "usage": llm_result.get("usage", {}),
            "elapsed_seconds": round(elapsed, 3),
        }

    results_by_host: dict[str, dict] = {}
    future_map = {}
    with ThreadPoolExecutor(max_workers=effective_workers) as executor:
        for host_ip in hosts:
            future = executor.submit(process_host, host_ip)
            future_map[future] = host_ip

        completed = 0
        try:
            for future in as_completed(future_map):
                result = future.result()
                completed += 1
                results_by_host[str(result["host_ip"])] = result
                print(
                    f"[{completed}/{total_hosts}] Device analyzed: {result['host_ip']} "
                    f"(services={int(result['service_digest_count'])}, "
                    f"{float(result['elapsed_seconds']):.2f}s)",
                    flush=True,
                )
        except Exception:
            for pending in future_map:
                pending.cancel()
            raise

    results = [results_by_host[host_ip] for host_ip in hosts if host_ip in results_by_host]

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "digest_dir": digest_dir.as_posix(),
        "output_dir": output_dir.as_posix(),
        "model": run_cfg.model,
        "temperature": run_cfg.temperature,
        "requested_workers": args.workers,
        "effective_workers": effective_workers,
        "processed_hosts": len(results),
        "outputs": results,
    }
    write_json(output_dir / "run_report.json", report)

    print(f"Model: {run_cfg.model}", flush=True)
    print(f"Processed hosts: {len(results)}", flush=True)
    print(f"Report: {output_dir / 'run_report.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
