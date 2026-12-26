#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _as_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(x) for x in value if str(x).strip()]
    if value is None:
        return []
    text = str(value).strip()
    return [text] if text else []


def _unique_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def _mermaid_node_id(host: str) -> str:
    return host.replace(".", "_").replace("-", "_")


def _collect_hosts(result_payload: dict, event_diag: dict) -> list[str]:
    input_context = result_payload.get("input_context", {})
    topology = input_context.get("topology", {}) if isinstance(input_context, dict) else {}
    hosts = []
    if isinstance(topology, dict):
        hosts.extend(str(item) for item in topology.get("hosts", []))

    host_analyses = result_payload.get("host_analyses", [])
    if isinstance(host_analyses, list):
        hosts.extend(
            str(item.get("host_ip") or "")
            for item in host_analyses
            if isinstance(item, dict)
        )

    host_temporal_features = result_payload.get("host_temporal_features", {})
    if isinstance(host_temporal_features, dict):
        hosts.extend(str(item) for item in host_temporal_features.keys())

    primary_host = str(event_diag.get("primary_failed_host") or "")
    if primary_host:
        hosts.append(primary_host)

    for cause in event_diag.get("suspected_root_causes", []):
        if not isinstance(cause, dict):
            continue
        hosts.extend(_as_list(cause.get("impacted_hosts")))

    return sorted(_unique_preserve_order(hosts))


def _build_mermaid_graph(result_payload: dict, event_diag: dict) -> str:
    input_context = result_payload.get("input_context", {})
    topology = input_context.get("topology", {}) if isinstance(input_context, dict) else {}
    labels = input_context.get("labels", {}) if isinstance(input_context, dict) else {}
    hosts = _collect_hosts(result_payload, event_diag)
    primary_host = str(event_diag.get("primary_failed_host") or "")
    final_diag = event_diag.get("final_diagnosis", {})
    default_label = _short_propagation_label(
        final_diag.get("root_cause_category", "") if isinstance(final_diag, dict) else ""
    )
    impacted_hosts: set[str] = set()
    secondary_faults = []
    if isinstance(labels, dict):
        secondary_faults = [
            item for item in labels.get("secondary_faults", []) if isinstance(item, dict)
        ]

    topology_edges: list[tuple[str, str]] = []
    if isinstance(topology, dict):
        for edge in topology.get("edges", []):
            if not isinstance(edge, list) or len(edge) != 2:
                continue
            source = str(edge[0] or "").strip()
            target = str(edge[1] or "").strip()
            if source and target:
                topology_edges.append((source, target))

    propagation_edge_labels: dict[tuple[str, str], str] = {}
    if primary_host:
        for cause in event_diag.get("suspected_root_causes", []):
            if not isinstance(cause, dict):
                continue
            raw_label = str(cause.get("cause") or "").strip()
            label = _short_propagation_label(raw_label)
            if label == "impact" and default_label != "impact":
                label = default_label
            for host in _as_list(cause.get("impacted_hosts")):
                if host and host != primary_host:
                    impacted_hosts.add(host)
                    propagation_edge_labels.setdefault((primary_host, host), label)

    if not topology_edges and not propagation_edge_labels and primary_host and len(hosts) > 1:
        for host in hosts:
            if host != primary_host:
                impacted_hosts.add(host)
                propagation_edge_labels[(primary_host, host)] = "observed impact"

    secondary_hosts = {
        str(item.get("host_ip") or "").strip()
        for item in secondary_faults
        if str(item.get("host_ip") or "").strip()
    }

    lines = [
        "```mermaid",
        "flowchart LR",
        "  classDef host fill:#f8fafc,stroke:#64748b,stroke-width:1px,color:#0f172a;",
        "  classDef primaryHost fill:#fee2e2,stroke:#b91c1c,stroke-width:3px,color:#7f1d1d;",
        "  classDef secondaryHost fill:#fef3c7,stroke:#b45309,stroke-width:2px,color:#78350f;",
        "  classDef impactedHost fill:#ecfeff,stroke:#0f766e,stroke-width:2px,color:#134e4a;",
    ]
    for host in hosts:
        label = host
        if host == primary_host:
            label += "\\nPRIMARY"
        secondary = next(
            (item for item in secondary_faults if str(item.get("host_ip") or "") == host),
            None,
        )
        if isinstance(secondary, dict):
            label += f"\\nSECONDARY:{secondary.get('fault_category')}"
        node_id = _mermaid_node_id(host)
        lines.append(f'  {node_id}["{label}"]')
        if host == primary_host:
            lines.append(f"  class {node_id} primaryHost;")
        elif host in secondary_hosts:
            lines.append(f"  class {node_id} secondaryHost;")
        elif host in impacted_hosts:
            lines.append(f"  class {node_id} impactedHost;")
        else:
            lines.append(f"  class {node_id} host;")

    for edge_key in _unique_preserve_order([f"{a}|{b}" for a, b in topology_edges]):
        a, b = edge_key.split("|", 1)
        lines.append(f"  {_mermaid_node_id(a)} --- {_mermaid_node_id(b)}")

    for (source, target), label in propagation_edge_labels.items():
        lines.append(
            f"  {_mermaid_node_id(source)} -->|{label[:48]}| {_mermaid_node_id(target)}"
        )

    for index in range(len(topology_edges)):
        lines.append(
            f"  linkStyle {index} stroke:#94a3b8,stroke-width:2px,stroke-dasharray:4 3;"
        )
    for index in range(len(topology_edges), len(topology_edges) + len(propagation_edge_labels)):
        lines.append(
            f"  linkStyle {index} stroke:#ea580c,stroke-width:3px;"
        )

    lines.append("```")
    return "\n".join(lines)


def _append_evidence_refs(lines: list[str], refs: object, limit: int = 8) -> None:
    evidence_refs = _as_list(refs)[:limit]
    if not evidence_refs:
        return
    lines.append("Evidence Refs:")
    for ref in evidence_refs:
        lines.append(f"- `{ref}`")


def _short_propagation_label(raw_label: str) -> str:
    text = str(raw_label or "").lower()
    if any(token in text for token in ["shutdown", "power", "down", "sigterm"]):
        return "shutdown"
    if any(token in text for token in ["network", "partition", "isolat", "timeout", "connection"]):
        return "network impact"
    if any(token in text for token in ["config", "env", "bootstrap", "license", "template"]):
        return "config issue"
    if any(token in text for token in ["disk", "storage", "nvme", "archive", "mount"]):
        return "storage issue"
    if any(token in text for token in ["process", "restart", "crash", "service"]):
        return "service failure"
    return "impact"


def render_event_diagnosis_markdown(
    group_name: str,
    result_payload: dict,
    model: str,
) -> str:
    generated_at = str(result_payload.get("generated_at") or "")
    host_count = result_payload.get("host_count")
    llm = result_payload.get("llm", {})
    llm_output = llm.get("llm_output", {}) if isinstance(llm, dict) else {}
    event_diag = (
        llm_output.get("event_diagnosis", {}) if isinstance(llm_output, dict) else {}
    )
    if not isinstance(event_diag, dict):
        event_diag = {}

    final_diag = event_diag.get("final_diagnosis", {})
    if not isinstance(final_diag, dict):
        final_diag = {}

    lines: list[str] = []
    lines.append(f"# Event Diagnosis - {group_name}")
    lines.append("")
    lines.append("## Run Meta")
    lines.append(f"- generated_at: {generated_at}")
    lines.append(f"- model: {model}")
    lines.append(f"- host_count: {host_count}")
    lines.append("")

    executive_summary = str(event_diag.get("executive_summary") or "").strip()
    if executive_summary:
        lines.append("## Executive Summary")
        lines.append(executive_summary)
        lines.append("")

    lines.append("## Final Verdict")
    lines.append(f"- overall_severity: {event_diag.get('overall_severity', 'unknown')}")
    lines.append(
        f"- primary_failed_host: {event_diag.get('primary_failed_host', 'unknown')}"
    )
    lines.append(
        f"- root_cause_category: {final_diag.get('root_cause_category', 'unknown')}"
    )
    lines.append(f"- confidence: {final_diag.get('confidence', 'unknown')}")
    lines.append("")

    statement = str(final_diag.get("statement") or "").strip()
    if statement:
        lines.append("### Statement")
        lines.append(statement)
        lines.append("")

    differential = str(final_diag.get("differential_rationale") or "").strip()
    if differential:
        lines.append("### Differential Rationale")
        lines.append(differential)
        lines.append("")

    adopted = _as_list(final_diag.get("adopted_rule_candidates"))
    if adopted:
        lines.append("### Adopted Rule Candidates")
        for item in adopted:
            lines.append(f"- {item}")
        lines.append("")

    input_context = result_payload.get("input_context", {})
    topology = input_context.get("topology", {}) if isinstance(input_context, dict) else {}
    has_topology = isinstance(topology, dict) and bool(topology.get("edges"))

    lines.append("## Topology And Propagation")
    if has_topology:
        lines.append("Topology edges come from the input manifest; directed arrows show inferred propagation.")
    else:
        lines.append("No topology manifest was available for this event; the diagram below shows inferred propagation only.")
    lines.append("Primary host is highlighted in red; amber nodes mark secondary faults; teal nodes mark directly impacted hosts.")
    lines.append("")
    lines.append(_build_mermaid_graph(result_payload=result_payload, event_diag=event_diag))
    lines.append("")

    propagation = event_diag.get("fault_propagation", [])
    if isinstance(propagation, list) and propagation:
        lines.append("## Fault Propagation")
        for idx, item in enumerate(propagation, start=1):
            if not isinstance(item, dict):
                continue
            lines.append(f"{idx}. {str(item.get('stage') or 'unknown stage')}")
            description = str(item.get("description") or "").strip()
            if description:
                lines.append(description)
            _append_evidence_refs(lines, item.get("evidence_refs"))
            lines.append("")

    root_causes = event_diag.get("suspected_root_causes", [])
    if isinstance(root_causes, list) and root_causes:
        lines.append("## Suspected Root Causes")
        for idx, cause in enumerate(root_causes, start=1):
            if not isinstance(cause, dict):
                continue
            lines.append(
                f"{idx}. {str(cause.get('cause') or 'unknown cause')} "
                f"(confidence={str(cause.get('confidence') or 'unknown')})"
            )
            impacted_hosts = _as_list(cause.get("impacted_hosts"))
            if impacted_hosts:
                lines.append(f"   - impacted_hosts: {', '.join(impacted_hosts)}")
            impacted_services = _as_list(cause.get("impacted_services"))
            if impacted_services:
                lines.append(f"   - impacted_services: {', '.join(impacted_services)}")
            evidence_refs = _as_list(cause.get("evidence_refs"))
            if evidence_refs:
                lines.append("   - evidence_refs:")
                for ref in evidence_refs[:8]:
                    lines.append(f"     - `{ref}`")
        lines.append("")

    rule_candidates = result_payload.get("rule_candidates", [])
    if isinstance(rule_candidates, list) and rule_candidates:
        lines.append("## Rule Candidates")
        for idx, item in enumerate(rule_candidates, start=1):
            if not isinstance(item, dict):
                continue
            lines.append(
                f"{idx}. hypothesis={str(item.get('hypothesis') or 'unknown')} "
                f"target_host={str(item.get('target_host') or 'unknown')} "
                f"score={str(item.get('score') or 'unknown')}"
            )
            rationale = str(item.get("rationale") or "").strip()
            if rationale:
                lines.append(rationale)
            _append_evidence_refs(lines, item.get("evidence_refs"), limit=6)
            lines.append("")

    noise_candidates = result_payload.get("background_noise_candidates", [])
    if isinstance(noise_candidates, list) and noise_candidates:
        lines.append("## Background Noise Candidates")
        for item in noise_candidates:
            if not isinstance(item, dict):
                continue
            signal = str(item.get("signal") or "unknown")
            hosts = _as_list(item.get("hosts"))
            prevalence = item.get("prevalence_host_count")
            lines.append(
                f"- signal={signal}, prevalence_host_count={prevalence}, hosts={', '.join(hosts)}"
            )
            _append_evidence_refs(lines, item.get("evidence_refs"), limit=6)
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def print_cli_summary(result_payload: dict) -> None:
    llm = result_payload.get("llm", {})
    llm_output = llm.get("llm_output", {}) if isinstance(llm, dict) else {}
    event_diag = (
        llm_output.get("event_diagnosis", {}) if isinstance(llm_output, dict) else {}
    )
    if not isinstance(event_diag, dict):
        print("Diagnosis summary: unavailable (unexpected response schema).", flush=True)
        return

    final_diag = event_diag.get("final_diagnosis", {})
    if not isinstance(final_diag, dict):
        final_diag = {}

    primary_host = str(event_diag.get("primary_failed_host") or "unknown")
    category = str(final_diag.get("root_cause_category") or "unknown")
    confidence = str(final_diag.get("confidence") or "unknown")
    statement = str(final_diag.get("statement") or "").strip()

    print("\n=== Event Diagnosis Summary ===", flush=True)
    print(f"Primary failed host: {primary_host}", flush=True)
    print(f"Root cause category: {category}", flush=True)
    print(f"Confidence: {confidence}", flush=True)
    if statement:
        print(f"Statement: {statement}", flush=True)
    print("===============================\n", flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run DeepSeek/OpenAI-compatible event-level root cause diagnosis from host analyses."
    )
    parser.add_argument(
        "--device-analysis-dir",
        required=True,
        help="Device analysis directory, e.g. experiments/output/device-analysis/<group>",
    )
    parser.add_argument(
        "--output-dir",
        default="experiments/output/event-diagnosis",
        help="Output root directory for event diagnosis reports.",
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
        "--features-report",
        default="",
        help="Optional feature report path. Default: experiments/output/feature-extract/reports/dbsLogs_features_report.<group>.json",
    )
    return parser


def main() -> int:
    from diagnosis.event_diagnoser import (
        EventDiagnosisRunConfig,
        build_background_noise_candidates,
        build_host_temporal_features,
        build_rule_candidates,
        call_event_diagnosis,
        finalize_event_output_payload,
        load_host_features_from_feature_report,
        read_json,
        write_json,
    )
    from diagnosis.openai_config import load_deepseek_config

    args = build_parser().parse_args()

    device_dir = Path(args.device_analysis_dir).resolve()
    group_name = device_dir.name
    output_root = Path(args.output_dir).resolve()
    output_dir = output_root / group_name
    run_report_path = device_dir / "run_report.json"

    if not device_dir.exists() or not device_dir.is_dir():
        raise SystemExit(f"Invalid --device-analysis-dir: {device_dir}")
    if not run_report_path.exists():
        raise SystemExit(f"Device analysis run_report not found: {run_report_path}")

    device_run_report = read_json(run_report_path)
    outputs = device_run_report.get("outputs", [])
    if not isinstance(outputs, list) or not outputs:
        raise SystemExit("No host outputs found in device-analysis run_report.json")

    digest_dir_text = str(device_run_report.get("digest_dir") or "").strip()
    input_context: dict[str, object] = {}
    if digest_dir_text:
        digest_dir = Path(digest_dir_text).resolve()
        digest_run_report_path = digest_dir / "run_report.json"
        if digest_run_report_path.exists():
            digest_run_report = read_json(digest_run_report_path)
            input_dir_text = str(digest_run_report.get("input_dir") or "").strip()
            if input_dir_text:
                input_dir = Path(input_dir_text).resolve()
                manifest_path = input_dir / "manifest.json"
                input_context = {
                    "input_dir": input_dir.as_posix(),
                    "manifest_path": manifest_path.as_posix(),
                }
                if manifest_path.exists():
                    manifest = read_json(manifest_path)
                    if isinstance(manifest, dict):
                        topology = manifest.get("topology", {})
                        labels = manifest.get("labels", {})
                        input_context["topology"] = topology if isinstance(topology, dict) else {}
                        input_context["labels"] = labels if isinstance(labels, dict) else {}
                        input_context["packet_file_count"] = len(
                            manifest.get("packet_files", [])
                            if isinstance(manifest.get("packet_files", []), list)
                            else []
                        )

    host_analyses: list[dict] = []
    total_hosts = len(outputs)
    for index, item in enumerate(outputs, start=1):
        host_ip = str(item.get("host_ip") or "unknown_host")
        rel_text = str(item.get("analysis_file") or "")
        if not rel_text:
            continue

        analysis_path = device_dir / rel_text
        if not analysis_path.exists():
            continue

        payload = read_json(analysis_path)
        llm = payload.get("llm", {})
        llm_output = llm.get("llm_output", {})
        device_analysis = llm_output.get("device_analysis", {})
        if not isinstance(device_analysis, dict):
            continue

        host_analyses.append(
            {
                "host_ip": host_ip,
                "analysis_file": rel_text,
                "service_digest_count": payload.get("service_digest_count"),
                "device_analysis": device_analysis,
            }
        )
        print(f"[{index}/{total_hosts}] Loaded host analysis: {host_ip}", flush=True)

    if not host_analyses:
        raise SystemExit("No valid host analysis payloads collected.")

    host_analyses = sorted(host_analyses, key=lambda x: str(x.get("host_ip") or ""))

    features_report_path = (
        Path(args.features_report).resolve() if args.features_report.strip() else None
    )
    host_temporal_features = load_host_features_from_feature_report(
        digest_group=group_name,
        features_report_path=features_report_path,
    )
    if not host_temporal_features:
        host_temporal_features = build_host_temporal_features(
            digest_dir=Path(device_run_report.get("digest_dir") or "")
        )
    rule_candidates = build_rule_candidates(
        host_analyses=host_analyses,
        host_temporal_features=host_temporal_features,
    )
    background_noise_candidates = build_background_noise_candidates(
        host_analyses=host_analyses,
        host_temporal_features=host_temporal_features,
    )

    deepseek_cfg = load_deepseek_config()
    run_cfg = EventDiagnosisRunConfig(
        model=args.model.strip() or deepseek_cfg.model,
        temperature=args.temperature,
    )

    llm_result = call_event_diagnosis(
        host_analyses=host_analyses,
        host_temporal_features=host_temporal_features,
        rule_candidates=rule_candidates,
        background_noise_candidates=background_noise_candidates,
        run_cfg=run_cfg,
    )

    llm_output = llm_result.get("llm_output", {})
    event_diag = (
        llm_output.get("event_diagnosis", {}) if isinstance(llm_output, dict) else {}
    )
    if isinstance(llm_output, dict):
        llm_result["llm_output"] = finalize_event_output_payload(
            llm_output,
            host_temporal_features=host_temporal_features,
            rule_candidates=rule_candidates,
            host_analyses=host_analyses,
        )

    result_payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "device_analysis_dir": device_dir.as_posix(),
        "host_count": len(host_analyses),
        "input_context": input_context,
        "host_analyses": host_analyses,
        "host_temporal_features": host_temporal_features,
        "rule_candidates": rule_candidates,
        "background_noise_candidates": background_noise_candidates,
        "llm": llm_result,
    }
    write_json(output_dir / "event_diagnosis.json", result_payload)

    diagnosis_markdown = render_event_diagnosis_markdown(
        group_name=group_name,
        result_payload=result_payload,
        model=run_cfg.model,
    )
    diagnosis_md_path = output_dir / "event_diagnosis.md"
    diagnosis_md_path.parent.mkdir(parents=True, exist_ok=True)
    diagnosis_md_path.write_text(diagnosis_markdown, encoding="utf-8")

    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "device_analysis_dir": device_dir.as_posix(),
        "output_dir": output_dir.as_posix(),
        "model": run_cfg.model,
        "temperature": run_cfg.temperature,
        "host_count": len(host_analyses),
        "output_file": "event_diagnosis.json",
        "markdown_output_file": "event_diagnosis.md",
        "usage": llm_result.get("usage", {}),
    }
    write_json(output_dir / "run_report.json", report)

    print_cli_summary(result_payload)

    print(f"Model: {run_cfg.model}", flush=True)
    print(f"Host analyses: {len(host_analyses)}", flush=True)
    print(f"Report: {output_dir / 'run_report.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
