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
        description="Render a lightweight fault propagation graph as Mermaid markdown."
    )
    parser.add_argument(
        "--manifest",
        default="",
        help="Mock manifest.json path (optional).",
    )
    parser.add_argument(
        "--event-diagnosis",
        default="",
        help="event_diagnosis.json path (optional).",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Output markdown file path.",
    )
    return parser


def main() -> int:
    from diagnosis.stage2_support import read_json

    args = build_parser().parse_args()
    manifest_path = Path(args.manifest).resolve() if args.manifest.strip() else None
    diagnosis_path = (
        Path(args.event_diagnosis).resolve() if args.event_diagnosis.strip() else None
    )
    if manifest_path is None and diagnosis_path is None:
        raise SystemExit("Please provide --manifest or --event-diagnosis.")

    hosts: list[str] = []
    topology_edges: list[tuple[str, str]] = []
    primary_host = ""
    secondary_faults: list[dict] = []
    propagation_edges: list[tuple[str, str, str]] = []
    title = "Fault Graph"

    if manifest_path is not None:
        manifest = read_json(manifest_path)
        title = str(manifest.get("case_id") or title)
        topology = manifest.get("topology", {})
        labels = manifest.get("labels", {})
        if isinstance(topology, dict):
            hosts = [str(item) for item in topology.get("hosts", [])]
            topology_edges = [
                (str(a), str(b))
                for a, b in topology.get("edges", [])
                if str(a).strip() and str(b).strip()
            ]
        if isinstance(labels, dict):
            primary_host = str(labels.get("primary_failed_host") or "")
            secondary_faults = [
                item for item in labels.get("secondary_faults", []) if isinstance(item, dict)
            ]

    if diagnosis_path is not None:
        payload = read_json(diagnosis_path)
        llm = payload.get("llm", {})
        llm_output = llm.get("llm_output", {}) if isinstance(llm, dict) else {}
        event_diag = (
            llm_output.get("event_diagnosis", {}) if isinstance(llm_output, dict) else {}
        )
        if isinstance(event_diag, dict):
            title = str(event_diag.get("primary_failed_host") or title)
            primary_host = str(event_diag.get("primary_failed_host") or primary_host)
            if not hosts:
                hosts = sorted(
                    str(item.get("host_ip") or "")
                    for item in (payload.get("host_temporal_features") or {}).values()
                    if isinstance(item, dict)
                )
            for cause in event_diag.get("suspected_root_causes", []):
                if not isinstance(cause, dict):
                    continue
                label = str(cause.get("cause") or "suspected")
                for host in cause.get("impacted_hosts", []):
                    host_text = str(host).strip()
                    if not host_text or host_text == primary_host:
                        continue
                    propagation_edges.append((primary_host, host_text, label))

    output_path = Path(args.output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [f"# {title}", "", "```mermaid", "flowchart LR"]
    for host in hosts:
        label = host
        if host == primary_host:
            label += "\\nPRIMARY"
        secondary_hit = next(
            (
                item
                for item in secondary_faults
                if str(item.get("host_ip") or "") == host
            ),
            None,
        )
        if isinstance(secondary_hit, dict):
            label += f"\\nSECONDARY:{secondary_hit.get('fault_category')}"
        lines.append(f'  {host.replace(".", "_")}["{label}"]')

    for source, target in topology_edges:
        lines.append(f"  {source.replace('.', '_')} --- {target.replace('.', '_')}")
    for source, target, label in propagation_edges:
        if not source or not target:
            continue
        lines.append(
            f"  {source.replace('.', '_')} -->|{label[:48]}| {target.replace('.', '_')}"
        )
    lines.extend(["```", ""])
    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Graph written: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
