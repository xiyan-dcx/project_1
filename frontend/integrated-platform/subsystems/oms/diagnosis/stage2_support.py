from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from diagnosis.evidence_retriever import SERVICE_ROLE_HINTS, record_score
from diagnosis.fault_taxonomy import FAULT_CATEGORIES

DEFAULT_HOSTS = ["10.0.3.12", "10.0.3.13", "10.0.3.14"]
SERVICE_LOG_FILENAMES = {
    "pengyun-console": "console.log.jsonl",
    "pengyun-datanode": "datanode.log.jsonl",
    "pengyun-deployment_daemon": "deployment-daemon.log.jsonl",
    "pengyun-drivercontainer": "drivercontainer.log.jsonl",
    "pengyun-facade_restful_proxy": "restful.log.jsonl",
    "pengyun-infocenter": "infocenter.log.jsonl",
    "pengyun-instancehub": "instansehub.log.jsonl",
    "pengyun-monitor_server": "monitorserver.log.jsonl",
    "pengyun-system_daemon": "systemdaemon.log.jsonl",
}
TOPOLOGY_TEMPLATES = {
    "line_3": {
        "description": "三节点线形拓扑，适合观察单点故障向两侧扩散。",
        "edges": [
            ["10.0.3.12", "10.0.3.13"],
            ["10.0.3.13", "10.0.3.14"],
        ],
    },
    "ring_3": {
        "description": "三节点环形拓扑，适合观察心跳与广播类异常。",
        "edges": [
            ["10.0.3.12", "10.0.3.13"],
            ["10.0.3.13", "10.0.3.14"],
            ["10.0.3.14", "10.0.3.12"],
        ],
    },
    "star_13": {
        "description": "以 10.0.3.13 为中心的星形拓扑。",
        "edges": [
            ["10.0.3.13", "10.0.3.12"],
            ["10.0.3.13", "10.0.3.14"],
        ],
    },
    "dual_access": {
        "description": "主机间双接入，存在主控与旁路两条通信路径。",
        "edges": [
            ["10.0.3.12", "10.0.3.13"],
            ["10.0.3.12", "10.0.3.14"],
            ["10.0.3.13", "10.0.3.14"],
        ],
    },
}
CASE_SERVICE_MAP = {
    "host_shutdown_or_poweroff": [
        "pengyun-console",
        "pengyun-datanode",
        "pengyun-system_daemon",
    ],
    "host_network_partition_or_isolation": [
        "pengyun-console",
        "pengyun-datanode",
        "pengyun-infocenter",
    ],
    "service_process_failure": [
        "pengyun-console",
        "pengyun-infocenter",
        "pengyun-instancehub",
    ],
    "storage_or_disk_failure": [
        "pengyun-datanode",
        "pengyun-infocenter",
        "pengyun-system_daemon",
    ],
    "config_or_env_misconfig": [
        "pengyun-deployment_daemon",
        "pengyun-infocenter",
        "pengyun-system_daemon",
    ],
}
NOISE_LIBRARY = {
    "storage_init_like": {
        "services": {"pengyun-datanode"},
        "lines": [
            (
                "WARN",
                "archive initializer noticed /dev/nvme1n1 but QuerySerialNumber returned empty during bootstrapping",
            ),
            (
                "WARN",
                "mount probe skipped archive /dev/nvme1n1 because initialization metadata was incomplete",
            ),
        ],
    },
    "config_or_env_init_like": {
        "services": {"pengyun-infocenter", "pengyun-system_daemon"},
        "lines": [
            (
                "WARN",
                "bootstrap template loader cannot find optional file /opt/pengyun/conf/alert-template.yaml",
            ),
            (
                "WARN",
                "license probe found placeholder configuration and kept default initialization path",
            ),
        ],
    },
    "warn_flood": {
        "services": {
            "pengyun-console",
            "pengyun-instancehub",
            "pengyun-system_daemon",
        },
        "lines": [
            (
                "WARN",
                "background health inspector emitted repeated WARN records while retrying a non-critical check",
            ),
        ],
    },
    "misleading_connection_refused": {
        "services": {"pengyun-console", "pengyun-drivercontainer"},
        "lines": [
            (
                "WARN",
                "connection refused on ephemeral monitoring port 18081; auto-retry succeeded on the next attempt",
            ),
        ],
    },
}
REAL_EVENT_MANUAL_LABELS = {
    "20260128_135949_shutdown13host": {
        "expected_primary_failed_host": "10.0.3.13",
        "expected_root_cause_category": "host_shutdown_or_poweroff",
        "event_type": "real",
        "manual_statement": "按事件名与人工标注语义，主机 10.0.3.13 关机/掉电为首发故障。",
    },
    "20260128_145731_shutdown12network": {
        "expected_primary_failed_host": "10.0.3.12",
        "expected_root_cause_category": "host_network_partition_or_isolation",
        "event_type": "real",
        "manual_statement": "按事件名与人工标注语义，主机 10.0.3.12 断网/网络隔离为首发故障。",
    },
}
PROMPT_OUTPUT_SCHEMA = {
    "scenario_summary": "string",
    "packet_drafts": [
        {
            "path": "host/service/log.input.json",
            "parse_bad_records": "integer",
            "evidence": [
                {
                    "timestamp": "ISO-8601",
                    "level": "INFO|WARN|ERROR",
                    "thread": "string",
                    "module": "string",
                    "line_no": "integer",
                    "message": "string",
                }
            ],
        }
    ],
}
COMPOUND_BLUEPRINTS = [
    ("host_network_partition_or_isolation", "storage_or_disk_failure"),
    ("host_network_partition_or_isolation", "config_or_env_misconfig"),
    ("host_shutdown_or_poweroff", "storage_or_disk_failure"),
    ("host_shutdown_or_poweroff", "config_or_env_misconfig"),
    ("service_process_failure", "storage_or_disk_failure"),
    ("service_process_failure", "config_or_env_misconfig"),
    ("storage_or_disk_failure", "config_or_env_misconfig"),
    ("storage_or_disk_failure", "service_process_failure"),
]
MESSAGE_LIBRARY = {
    "host_shutdown_or_poweroff": {
        "primary": {
            "pengyun-console": [
                (
                    "WARN",
                    "management endpoint on {host}:10000 is draining requests because the host is shutting down",
                ),
            ],
            "pengyun-datanode": [
                (
                    "WARN",
                    "DataNode on {host} received SIGTERM and started graceful shutdown for replica workers",
                ),
                (
                    "ERROR",
                    "abort outstanding replica writes because host {host} is powering off",
                ),
            ],
            "pengyun-system_daemon": [
                (
                    "ERROR",
                    "system shutdown sequence started on host {host}; sending stop signal to cluster services",
                ),
                ("ERROR", "System is going down for power off"),
                (
                    "WARN",
                    "no heartbeat will be emitted after host {host} shutdown",
                ),
            ],
        },
        "impacted": {
            "pengyun-console": [
                (
                    "ERROR",
                    "Timed out waiting to server: /{primary_host}:8020 receive response while fetching alert summary",
                ),
            ],
            "pengyun-datanode": [
                (
                    "ERROR",
                    "network: /{primary_host}:10011, caught an exception Connection refused during heartbeat",
                ),
                (
                    "WARN",
                    "reachable changed from true to false for peer {primary_host}",
                ),
            ],
            "pengyun-system_daemon": [
                (
                    "ERROR",
                    "no heartbeat from {primary_host} for 180000 ms; host is marked unavailable",
                ),
            ],
        },
    },
    "host_network_partition_or_isolation": {
        "primary": {
            "pengyun-console": [
                (
                    "ERROR",
                    "cannot reach peer {peer_a} from host {host}; cluster VIP ping timeout exceeded 3000 ms",
                ),
            ],
            "pengyun-datanode": [
                (
                    "ERROR",
                    "fail to send udp detect packet to {peer_b}\njava.net.SocketException: Network is unreachable",
                ),
                (
                    "WARN",
                    "channelInactive detected on replication channel between {host} and {peer_a}",
                ),
            ],
            "pengyun-infocenter": [
                (
                    "ERROR",
                    "metadata sync to {peer_a}:8020 failed because the channel was broken during broadcast",
                ),
            ],
        },
        "impacted": {
            "pengyun-console": [
                (
                    "ERROR",
                    "Timed out waiting to server: /{primary_host}:10000 while loading instance metadata",
                ),
            ],
            "pengyun-datanode": [
                (
                    "ERROR",
                    "network: /{primary_host}:10011, caught an exception Connection reset during ping",
                ),
                (
                    "WARN",
                    "lease extend failed because peer {primary_host} did not answer in time",
                ),
            ],
            "pengyun-infocenter": [
                (
                    "ERROR",
                    "failed to sync metadata from {primary_host}; leader election sees the peer as isolated",
                ),
            ],
        },
    },
    "service_process_failure": {
        "primary": {
            "pengyun-console": [
                (
                    "WARN",
                    "console retry loop observed InfoCenter service on {host} flapping between active and missing",
                ),
            ],
            "pengyun-infocenter": [
                (
                    "ERROR",
                    "InfoCenter process on {host} exited unexpectedly with code 137 and entered restart loop",
                ),
                (
                    "ERROR",
                    "RPC server on {host}:8020 is not bound because the service bootstrap failed",
                ),
            ],
            "pengyun-instancehub": [
                (
                    "WARN",
                    "instance registry on {host} cannot confirm InfoCenter liveness after repeated restart",
                ),
            ],
        },
        "impacted": {
            "pengyun-console": [
                (
                    "ERROR",
                    "cannot discover service metadata because InfoCenter on {primary_host} is unavailable",
                ),
            ],
            "pengyun-infocenter": [
                (
                    "WARN",
                    "standby metadata agent sees primary InfoCenter {primary_host} restarting and delays failover",
                ),
            ],
            "pengyun-instancehub": [
                (
                    "ERROR",
                    "instance registration to {primary_host}:8020 failed because the service process was not running",
                ),
            ],
        },
    },
    "storage_or_disk_failure": {
        "primary": {
            "pengyun-datanode": [
                (
                    "ERROR",
                    "disk /dev/nvme0n1 on {host} is missing; archive mount failed with IO error",
                ),
                (
                    "ERROR",
                    "archive initializer on {host} cannot read superblock because the device returned input/output error",
                ),
            ],
            "pengyun-infocenter": [
                (
                    "WARN",
                    "metadata marked datanode {host} as degraded because archive /dev/nvme0n1 is offline",
                ),
            ],
            "pengyun-system_daemon": [
                (
                    "ERROR",
                    "storage health checker on {host} reports mount failure for /dev/nvme0n1",
                ),
            ],
        },
        "impacted": {
            "pengyun-datanode": [
                (
                    "WARN",
                    "replica repair is delayed because primary archive on {primary_host} is unavailable",
                ),
            ],
            "pengyun-infocenter": [
                (
                    "ERROR",
                    "volume rebalance blocked because peer {primary_host} reports disk failure",
                ),
            ],
            "pengyun-system_daemon": [
                (
                    "WARN",
                    "cluster storage watcher is redistributing tasks after archive fault on {primary_host}",
                ),
            ],
        },
    },
    "config_or_env_misconfig": {
        "primary": {
            "pengyun-deployment_daemon": [
                (
                    "ERROR",
                    "deployment bootstrap on {host} cannot load /opt/pengyun/conf/cluster.yaml: No such file or directory",
                ),
            ],
            "pengyun-infocenter": [
                (
                    "ERROR",
                    "license file is missing on {host}; InfoCenter initialization failed before binding the RPC port",
                ),
                (
                    "ERROR",
                    "template parse failed on {host} because configuration value cluster.name is empty",
                ),
            ],
            "pengyun-system_daemon": [
                (
                    "WARN",
                    "system daemon on {host} fell back to default environment because required config path was absent",
                ),
            ],
        },
        "impacted": {
            "pengyun-deployment_daemon": [
                (
                    "WARN",
                    "remote bootstrap from {primary_host} returned invalid configuration digest; deployment retries were deferred",
                ),
            ],
            "pengyun-infocenter": [
                (
                    "ERROR",
                    "metadata sync from {primary_host} was rejected because the cluster configuration checksum mismatched",
                ),
            ],
            "pengyun-system_daemon": [
                (
                    "WARN",
                    "system daemon cannot consume environment profile published by {primary_host}",
                ),
            ],
        },
    },
}

_ENV_PATTERN = re.compile(r"^\$\{([A-Z0-9_]+)\}$")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def allowed_services() -> list[str]:
    return sorted(SERVICE_ROLE_HINTS.keys())


def service_log_filename(service: str) -> str:
    return SERVICE_LOG_FILENAMES.get(service, f"{slugify(service)}.log.jsonl")


def service_source_file(host_ip: str, service: str) -> str:
    return f"{host_ip}/{service}/{service_log_filename(service)}"


def packet_rel_path(host_ip: str, service: str) -> str:
    return (
        f"{host_ip}/{service}/"
        f"{service_log_filename(service).replace('.jsonl', '.input.json')}"
    )


def build_real_baseline(project_root: Path) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    input_root = project_root / "experiments/output/input-build"
    digest_root = project_root / "experiments/output/digest"
    device_root = project_root / "experiments/output/device-analysis"
    event_root = project_root / "experiments/output/event-diagnosis"
    feature_root = project_root / "experiments/output/feature-extract/reports"

    for event_id, manual in REAL_EVENT_MANUAL_LABELS.items():
        input_dir = input_root / event_id
        digest_dir = digest_root / event_id
        device_dir = device_root / event_id
        diagnosis_dir = event_root / event_id
        feature_report = feature_root / f"dbsLogs_features_report.{event_id}.json"

        input_manifest = read_json(input_dir / "manifest.json")
        digest_report = read_json(digest_dir / "run_report.json")
        device_report = read_json(device_dir / "run_report.json")
        diagnosis_report = read_json(diagnosis_dir / "run_report.json")
        diagnosis_payload = read_json(diagnosis_dir / "event_diagnosis.json")
        feature_payload = read_json(feature_report)

        llm = diagnosis_payload.get("llm", {})
        llm_output = llm.get("llm_output", {}) if isinstance(llm, dict) else {}
        event_diag = (
            llm_output.get("event_diagnosis", {}) if isinstance(llm_output, dict) else {}
        )
        if not isinstance(event_diag, dict):
            event_diag = {}
        final_diag = event_diag.get("final_diagnosis", {})
        if not isinstance(final_diag, dict):
            final_diag = {}

        digest_tokens = sum(
            int((item.get("usage") or {}).get("total_tokens") or 0)
            for item in digest_report.get("outputs", [])
        )
        device_tokens = sum(
            int((item.get("usage") or {}).get("total_tokens") or 0)
            for item in device_report.get("outputs", [])
        )
        event_tokens = int((diagnosis_report.get("usage") or {}).get("total_tokens") or 0)

        events.append(
            {
                "event_id": event_id,
                "input_dir": input_dir.as_posix(),
                "digest_dir": digest_dir.as_posix(),
                "device_analysis_dir": device_dir.as_posix(),
                "event_diagnosis_dir": diagnosis_dir.as_posix(),
                "feature_report": feature_report.as_posix(),
                "packet_count": len(input_manifest.get("packet_files", [])),
                "structured_record_count": int(
                    ((feature_payload.get("aggregate") or {}).get("total_records") or 0)
                ),
                "current_pipeline_result": {
                    "primary_failed_host": event_diag.get("primary_failed_host"),
                    "root_cause_category": final_diag.get("root_cause_category"),
                    "statement": final_diag.get("statement"),
                    "confidence": final_diag.get("confidence"),
                },
                "manual_ground_truth": manual,
                "expected_regression": {
                    "primary_failed_host": str(
                        event_diag.get("primary_failed_host")
                        or manual.get("expected_primary_failed_host")
                    ),
                    "root_cause_category": str(
                        final_diag.get("root_cause_category")
                        or manual.get("expected_root_cause_category")
                    ),
                },
                "token_usage": {
                    "digest_total_tokens": digest_tokens,
                    "device_total_tokens": device_tokens,
                    "event_total_tokens": event_tokens,
                    "pipeline_total_tokens": digest_tokens + device_tokens + event_tokens,
                },
            }
        )

    aggregate = {
        "event_count": len(events),
        "packet_count": sum(int(item.get("packet_count") or 0) for item in events),
        "structured_record_count": sum(
            int(item.get("structured_record_count") or 0) for item in events
        ),
        "pipeline_total_tokens": sum(
            int((item.get("token_usage") or {}).get("pipeline_total_tokens") or 0)
            for item in events
        ),
    }
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "stage2_real_baseline",
        "events": events,
        "aggregate": aggregate,
    }


def _expected_impacted_hosts(primary_host: str) -> list[str]:
    return [host for host in DEFAULT_HOSTS if host != primary_host]


def _services_for_fault_category(fault_category: str) -> list[str]:
    return list(CASE_SERVICE_MAP.get(fault_category, []))


def services_for_spec(spec: dict[str, Any]) -> list[str]:
    return sorted(
        set(_services_for_fault_category(str(spec.get("fault_category") or "")))
        | {
            str(item_service)
            for secondary in spec.get("secondary_faults", [])
            for item_service in _services_for_fault_category(
                str(secondary.get("fault_category") or "")
            )
        }
    )


def build_case_specs() -> list[dict[str, Any]]:
    specs: list[dict[str, Any]] = []
    topology_names = list(TOPOLOGY_TEMPLATES.keys())
    noise_pairs = [
        ["storage_init_like"],
        ["config_or_env_init_like"],
        ["warn_flood"],
        ["misleading_connection_refused"],
        ["storage_init_like", "warn_flood"],
        ["config_or_env_init_like", "misleading_connection_refused"],
    ]

    for cat_index, category in enumerate(FAULT_CATEGORIES):
        base_services = _services_for_fault_category(category)
        for case_index in range(4):
            primary_host = DEFAULT_HOSTS[(cat_index + case_index) % len(DEFAULT_HOSTS)]
            specs.append(
                {
                    "case_id": f"clean_{category}_{case_index + 1:02d}",
                    "dataset_split": "clean",
                    "topology_template": topology_names[
                        (cat_index + case_index) % len(topology_names)
                    ],
                    "fault_category": category,
                    "primary_failed_host": primary_host,
                    "secondary_faults": [],
                    "noise_profile": [],
                    "difficulty": ["easy", "easy", "medium", "hard"][case_index],
                    "expected_root_cause_category": category,
                    "expected_impacted_hosts": _expected_impacted_hosts(primary_host),
                    "expected_impacted_services": base_services,
                }
            )

        for case_index in range(2):
            primary_host = DEFAULT_HOSTS[(cat_index + case_index + 1) % len(DEFAULT_HOSTS)]
            specs.append(
                {
                    "case_id": f"noise_{category}_{case_index + 1:02d}",
                    "dataset_split": "noise",
                    "topology_template": topology_names[
                        (cat_index + case_index + 2) % len(topology_names)
                    ],
                    "fault_category": category,
                    "primary_failed_host": primary_host,
                    "secondary_faults": [],
                    "noise_profile": noise_pairs[(cat_index * 2 + case_index) % len(noise_pairs)],
                    "difficulty": ["medium", "hard"][case_index],
                    "expected_root_cause_category": category,
                    "expected_impacted_hosts": _expected_impacted_hosts(primary_host),
                    "expected_impacted_services": base_services,
                }
            )

    for case_index, (primary_category, secondary_category) in enumerate(
        COMPOUND_BLUEPRINTS, start=1
    ):
        primary_host = DEFAULT_HOSTS[(case_index - 1) % len(DEFAULT_HOSTS)]
        secondary_host = DEFAULT_HOSTS[case_index % len(DEFAULT_HOSTS)]
        services = sorted(
            set(_services_for_fault_category(primary_category))
            | set(_services_for_fault_category(secondary_category))
        )
        specs.append(
            {
                "case_id": f"compound_{primary_category}__{secondary_category}_{case_index:02d}",
                "dataset_split": "compound",
                "topology_template": topology_names[(case_index - 1) % len(topology_names)],
                "fault_category": primary_category,
                "primary_failed_host": primary_host,
                "secondary_faults": [
                    {
                        "fault_category": secondary_category,
                        "host_ip": secondary_host,
                    }
                ],
                "noise_profile": ["warn_flood"],
                "difficulty": "hard",
                "expected_root_cause_category": primary_category,
                "expected_impacted_hosts": _expected_impacted_hosts(primary_host),
                "expected_impacted_services": services,
            }
        )

    return sorted(specs, key=lambda item: str(item.get("case_id") or ""))


def build_topology(spec: dict[str, Any]) -> dict[str, Any]:
    template_name = str(spec.get("topology_template") or "line_3")
    template = TOPOLOGY_TEMPLATES.get(template_name, TOPOLOGY_TEMPLATES["line_3"])
    return {
        "template": template_name,
        "description": template["description"],
        "hosts": list(DEFAULT_HOSTS),
        "edges": template["edges"],
    }


def _packet_generation_guidance(spec: dict[str, Any], host_role: str, service: str) -> str:
    fault_category = str(spec.get("fault_category") or "")
    if host_role == "primary":
        return (
            f"该 packet 对应首发主机上的 {service}，应突出 {fault_category} 的直接根因信号，"
            "不要把结论写成泛泛的集群不可用。"
        )
    if host_role == "secondary":
        return (
            f"该 packet 对应次要故障主机上的 {service}，应保留明显异常，但强度必须弱于 primary root cause。"
        )
    return (
        f"该 packet 对应受影响主机上的 {service}，应主要体现来自 primary host 的下游症状、重试、超时或依赖失败。"
    )


def build_packet_plan(spec: dict[str, Any]) -> list[dict[str, Any]]:
    topology = build_topology(spec)
    plan: list[dict[str, Any]] = []
    for host_ip in topology["hosts"]:
        host_role = _host_role(host_ip=host_ip, spec=spec)
        for service in services_for_spec(spec):
            templates = _message_templates(
                fault_category=str(spec.get("fault_category") or ""),
                role=host_role,
                service=service,
            )
            if host_role == "secondary":
                secondary = spec.get("secondary_faults", [])
                if secondary:
                    templates = _message_templates(
                        fault_category=str(secondary[0].get("fault_category") or ""),
                        role="primary",
                        service=service,
                    )
            if not templates:
                continue

            plan.append(
                {
                    "path": packet_rel_path(host_ip=host_ip, service=service),
                    "host_ip": host_ip,
                    "host_role": host_role,
                    "service": service,
                    "service_role": SERVICE_ROLE_HINTS[service],
                    "source_file": service_source_file(host_ip=host_ip, service=service),
                    "fault_focus": (
                        str(spec.get("fault_category") or "")
                        if host_role != "secondary"
                        else str(
                            ((spec.get("secondary_faults") or [{}])[0]).get(
                                "fault_category"
                            )
                            or ""
                        )
                    ),
                    "guidance": _packet_generation_guidance(
                        spec=spec,
                        host_role=host_role,
                        service=service,
                    ),
                }
            )
    return plan


def _example_paths(project_root: Path) -> list[Path]:
    preferred = [
        "experiments/output/input-build/20260128_135949_shutdown13host/10.0.3.12/pengyun-console/console.log.input.json",
        "experiments/output/input-build/20260128_135949_shutdown13host/10.0.3.12/pengyun-datanode/datanode.log.input.json",
        "experiments/output/input-build/20260128_135949_shutdown13host/10.0.3.13/pengyun-system_daemon/systemdaemon.log.input.json",
        "experiments/output/input-build/20260128_135949_shutdown13host/10.0.3.14/pengyun-instancehub/instansehub.log.input.json",
        "experiments/output/input-build/20260128_145731_shutdown12network/10.0.3.12/pengyun-datanode/datanode.log.input.json",
        "experiments/output/input-build/20260128_145731_shutdown12network/10.0.3.12/pengyun-infocenter/infocenter.log.input.json",
        "experiments/output/input-build/20260128_145731_shutdown12network/10.0.3.13/pengyun-console/console.log.input.json",
        "experiments/output/input-build/20260128_145731_shutdown12network/10.0.3.13/pengyun-system_daemon/systemdaemon.log.input.json",
        "experiments/output/input-build/20260128_145731_shutdown12network/10.0.3.14/pengyun-datanode/datanode.log.input.json",
        "experiments/output/input-build/20260128_145731_shutdown12network/10.0.3.14/pengyun-infocenter/infocenter.log.input.json",
    ]
    paths = [project_root / item for item in preferred if (project_root / item).exists()]
    if paths:
        return paths
    return sorted(
        (project_root / "experiments/output/input-build").glob("*/*/*/*.input.json"),
        key=lambda path: path.as_posix(),
    )


def build_few_shot_examples(project_root: Path, limit: int = 10) -> dict[str, Any]:
    examples: list[dict[str, Any]] = []
    for path in _example_paths(project_root)[:limit]:
        packet = read_json(path)
        examples.append(
            {
                "example_id": path.stem,
                "event_id": path.parts[-4],
                "packet_file": path.as_posix(),
                "host_ip": packet.get("host_ip"),
                "service": packet.get("service"),
                "feature_summary": {
                    "parse_ok_rate": ((packet.get("feature_summary") or {}).get("parse_ok_rate")),
                    "keyword_counts": ((packet.get("feature_summary") or {}).get("keyword_counts")),
                    "state_change_counts": ((packet.get("feature_summary") or {}).get("state_change_counts")),
                },
                "evidence_preview": (packet.get("evidence") or [])[:2],
            }
        )
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": "real_packet_examples",
        "example_count": len(examples),
        "examples": examples,
    }


def _render_case_summary(spec: dict[str, Any], topology: dict[str, Any]) -> str:
    split_name = {
        "clean": "单故障 clean case",
        "noise": "含干扰项的 noise case",
        "compound": "复合故障 compound case",
    }.get(str(spec.get("dataset_split") or ""), "mock case")
    secondary = spec.get("secondary_faults", [])
    secondary_text = (
        f"，次要故障 {secondary}" if isinstance(secondary, list) and secondary else ""
    )
    return (
        f"{split_name}；主故障为 {spec.get('fault_category')}，首发主机 "
        f"{spec.get('primary_failed_host')}，拓扑模板 {topology.get('template')}{secondary_text}。"
    )


def build_mock_generation_prompt(
    spec: dict[str, Any],
    topology: dict[str, Any],
    few_shot_examples: dict[str, Any],
) -> dict[str, Any]:
    example_rows = []
    for item in few_shot_examples.get("examples", [])[:10]:
        if not isinstance(item, dict):
            continue
        example_rows.append(
            {
                "host_ip": item.get("host_ip"),
                "service": item.get("service"),
                "packet_file": item.get("packet_file"),
                "feature_summary": item.get("feature_summary"),
                "evidence_preview": item.get("evidence_preview"),
            }
        )

    system_prompt = (
        "你是网络集群故障诊断数据工程师。"
        "请基于给定场景规格、required_packet_plan 和 few-shot 样例，生成 clean mock case 的 packet drafts。"
        "输出必须是严格 JSON，只能输出指定 schema。"
        "约束："
        "1) 必须覆盖 required_packet_plan 中的全部 path，不能遗漏，也不要新增计划外 path。"
        "2) evidence 里的 message 要体现具体故障场景，禁止输出模板说明文字。"
        "3) primary host 上的直接根因信号必须强于受影响主机上的下游症状。"
        "4) 只生成日志摘要输入草稿，不要输出最终诊断结论。"
        "5) timestamp 要保持同一事件窗口内的合理先后关系。"
    )
    user_payload = {
        "task": "Generate one mock benchmark case.",
        "case_spec": spec,
        "topology": topology,
        "required_packet_plan": build_packet_plan(spec),
        "few_shot_examples": example_rows,
        "output_schema": PROMPT_OUTPUT_SCHEMA,
    }
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "case_id": spec.get("case_id"),
        "system_prompt": system_prompt,
        "user_payload": user_payload,
    }


def _instance_id(case_id: str, host_ip: str, service: str) -> str:
    digits = "".join(ch for ch in case_id if ch.isdigit())[-6:] or "000001"
    service_seed = str(sum(ord(ch) for ch in service) % 10000).zfill(4)
    host_seed = host_ip.split(".")[-1].zfill(2)
    return f"{digits}{host_seed}{service_seed}"


def _host_role(host_ip: str, spec: dict[str, Any]) -> str:
    if host_ip == str(spec.get("primary_failed_host") or ""):
        return "primary"
    for secondary in spec.get("secondary_faults", []):
        if str(secondary.get("host_ip") or "") == host_ip:
            return "secondary"
    return "impacted"


def _message_templates(
    fault_category: str,
    role: str,
    service: str,
) -> list[tuple[str, str]]:
    category_map = MESSAGE_LIBRARY.get(fault_category, {})
    role_map = category_map.get(role, {})
    if service in role_map:
        return list(role_map[service])
    return list(role_map.get(next(iter(role_map.keys()), ""), []))


def _noise_lines(noise_tags: list[str], service: str) -> list[tuple[str, str]]:
    lines: list[tuple[str, str]] = []
    for tag in noise_tags:
        item = NOISE_LIBRARY.get(tag)
        if not item:
            continue
        if service not in item["services"]:
            continue
        lines.extend(item["lines"])
    return lines


def _timestamps_for_role(
    base_time: datetime,
    role: str,
    fault_category: str,
    message_count: int,
) -> list[str]:
    if role == "primary" and fault_category == "host_shutdown_or_poweroff":
        start_offset = 30
        step = 55
    elif role == "primary":
        start_offset = 200
        step = 40
    elif role == "secondary":
        start_offset = 260
        step = 45
    else:
        start_offset = 300
        step = 35
    return [
        (base_time + timedelta(seconds=start_offset + step * index)).isoformat(
            timespec="seconds"
        )
        for index in range(message_count)
    ]


def _case_time_offset_days(case_id: str) -> int:
    match = re.search(r"_(\d{2})$", case_id)
    numeric = int(match.group(1)) if match else 1
    prefix = case_id.split("_", 1)[0]
    split_offset = {"clean": 0, "noise": 40, "compound": 80}.get(prefix, 0)
    return split_offset + numeric


def _format_message(
    template: str,
    host_ip: str,
    primary_host: str,
    peer_hosts: list[str],
) -> str:
    peer_a = peer_hosts[0] if peer_hosts else primary_host
    peer_b = peer_hosts[1] if len(peer_hosts) > 1 else peer_a
    return template.format(
        host=host_ip,
        primary_host=primary_host,
        peer_a=peer_a,
        peer_b=peer_b,
    )


def _build_evidence_items(
    case_id: str,
    host_ip: str,
    service: str,
    spec: dict[str, Any],
    role: str,
    noise_tags: list[str],
) -> list[dict[str, Any]]:
    primary_host = str(spec.get("primary_failed_host") or "")
    peer_hosts = [host for host in DEFAULT_HOSTS if host != host_ip]
    base_time = datetime(2026, 2, 1, 9, 30, 0) + timedelta(
        days=_case_time_offset_days(case_id)
    )
    templates = _message_templates(str(spec.get("fault_category") or ""), role, service)
    if role == "secondary":
        secondary = spec.get("secondary_faults", [])
        if secondary:
            templates = _message_templates(
                str(secondary[0].get("fault_category") or ""), "primary", service
            )
    lines: list[tuple[str, str]] = list(templates)
    if noise_tags:
        lines.extend(_noise_lines(noise_tags=noise_tags, service=service))

    if not lines:
        return []

    timestamps = _timestamps_for_role(
        base_time=base_time,
        role=role,
        fault_category=str(spec.get("fault_category") or ""),
        message_count=len(lines),
    )
    source_file = f"{host_ip}/{service}/{service_log_filename(service)}"

    items: list[dict[str, Any]] = []
    for index, ((level, template), timestamp) in enumerate(zip(lines, timestamps), start=1):
        message = _format_message(
            template=template,
            host_ip=host_ip,
            primary_host=primary_host,
            peer_hosts=peer_hosts,
        )
        score, keywords, state_changes = record_score(
            {"level": level, "message": message, "parse_ok": True}
        )
        items.append(
            {
                "score": round(score, 3),
                "timestamp": timestamp,
                "level": level,
                "thread": f"{slugify(service)}-worker-{index}",
                "module": f"mock.{slugify(service)}.{role}",
                "line_no": 100 + index * 17,
                "message": message,
                "keywords": keywords,
                "state_changes": state_changes,
                "source_file": source_file,
            }
        )

    return items


def _feature_and_rule_summary(
    case_id: str,
    host_ip: str,
    service: str,
    evidence: list[dict[str, Any]],
    peer_hosts: list[str],
    parse_bad_records: int,
) -> tuple[dict[str, Any], dict[str, Any], int]:
    level_counts = Counter(str(item.get("level") or "UNKNOWN") for item in evidence)
    keyword_counts = Counter()
    state_counts = Counter()
    for item in evidence:
        keyword_counts.update(item.get("keywords", []))
        state_counts.update(item.get("state_changes", []))

    total_records = max(160, len(evidence) * 45)
    parse_ok_records = total_records - parse_bad_records
    first_timestamp = min(str(item.get("timestamp") or "") for item in evidence)
    last_timestamp = max(str(item.get("timestamp") or "") for item in evidence)
    top_ips = [
        {"ip": host_ip, "count": total_records // 2},
        *[
            {"ip": peer, "count": total_records // (3 + idx)}
            for idx, peer in enumerate(peer_hosts, start=1)
        ],
    ]
    top_time_windows = Counter(str(item.get("timestamp") or "")[:16] for item in evidence)
    feature_summary = {
        "total_records": total_records,
        "parse_ok_records": parse_ok_records,
        "parse_bad_records": parse_bad_records,
        "parse_ok_rate": round(parse_ok_records / total_records, 6),
        "first_timestamp": first_timestamp,
        "last_timestamp": last_timestamp,
        "level_counts": dict(level_counts),
        "format_counts": {
            "java_like": parse_ok_records,
            **({"unknown": parse_bad_records} if parse_bad_records else {}),
        },
        "keyword_counts": dict(keyword_counts),
        "state_change_counts": dict(state_counts),
        "top_ips": top_ips,
        "top_instance_ids": [
            {
                "instance_id": _instance_id(case_id=case_id, host_ip=host_ip, service=service),
                "count": len(evidence) * 6,
            }
        ],
    }
    rule_summary = {
        "level_counts": dict(level_counts),
        "keyword_counts": dict(keyword_counts),
        "state_change_counts": dict(state_counts),
        "top_time_windows": [
            {"minute": minute, "count": count}
            for minute, count in top_time_windows.most_common(10)
        ],
    }
    return feature_summary, rule_summary, total_records


def build_mock_manifest(
    spec: dict[str, Any],
    packet_files: list[str],
    scenario_summary: str | None = None,
    impacted_services: set[str] | None = None,
) -> dict[str, Any]:
    topology = build_topology(spec)
    impacted_service_names = sorted(
        set(spec.get("expected_impacted_services", []))
        | set(impacted_services or set())
    )
    return {
        "case_id": str(spec.get("case_id") or ""),
        "source": "mock",
        "scenario_summary": scenario_summary or _render_case_summary(spec=spec, topology=topology),
        "labels": {
            "dataset_split": spec.get("dataset_split"),
            "fault_category": spec.get("fault_category"),
            "primary_failed_host": spec.get("primary_failed_host"),
            "expected_root_cause_category": spec.get("expected_root_cause_category"),
            "secondary_faults": spec.get("secondary_faults", []),
            "expected_impacted_hosts": spec.get("expected_impacted_hosts", []),
            "expected_impacted_services": impacted_service_names,
        },
        "noise_tags": [str(item) for item in spec.get("noise_profile", [])],
        "topology": topology,
        "acceptance_checks": {
            "required_primary_failed_host": spec.get("primary_failed_host"),
            "required_root_cause_category": spec.get("expected_root_cause_category"),
            "minimum_impacted_host_count": len(spec.get("expected_impacted_hosts", [])),
            "noise_must_be_secondary": True,
        },
        "packet_files": sorted(packet_files),
    }


def _coerce_iso_timestamp(raw_value: object, fallback: str) -> str:
    text = str(raw_value or "").strip()
    if not text:
        return fallback
    try:
        return datetime.fromisoformat(text).isoformat(timespec="seconds")
    except ValueError:
        return fallback


def _normalize_draft_evidence(
    *,
    case_id: str,
    host_ip: str,
    service: str,
    evidence_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    base_time = datetime(2026, 2, 1, 9, 30, 0) + timedelta(
        days=_case_time_offset_days(case_id)
    )
    source_file = service_source_file(host_ip=host_ip, service=service)
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(evidence_rows, start=1):
        raw_message = ""
        if isinstance(item, dict):
            raw_message = str(item.get("message") or item.get("text") or "").strip()
        elif item is not None:
            raw_message = str(item).strip()
            item = {}
        else:
            item = {}
        if not raw_message:
            continue

        fallback_ts = (
            base_time + timedelta(seconds=120 + index * 35)
        ).isoformat(timespec="seconds")
        level = str((item.get("level") if isinstance(item, dict) else "") or "WARN").upper()
        if level not in {"INFO", "WARN", "ERROR"}:
            level = "WARN"
        score, keywords, state_changes = record_score(
            {"level": level, "message": raw_message, "parse_ok": True}
        )
        normalized.append(
            {
                "score": round(score, 3),
                "timestamp": _coerce_iso_timestamp(
                    (item.get("timestamp") if isinstance(item, dict) else ""),
                    fallback=fallback_ts,
                ),
                "level": level,
                "thread": str(
                    (item.get("thread") if isinstance(item, dict) else "")
                    or f"{slugify(service)}-worker-{index}"
                ),
                "module": str(
                    (item.get("module") if isinstance(item, dict) else "")
                    or f"llm.mock.{slugify(service)}"
                ),
                "line_no": int(
                    (item.get("line_no") if isinstance(item, dict) and isinstance(item.get("line_no"), int) else 100 + index * 17)
                ),
                "message": raw_message,
                "keywords": keywords,
                "state_changes": state_changes,
                "source_file": source_file,
            }
        )
    return normalized


def build_case_payload_from_llm_output(
    spec: dict[str, Any],
    llm_output: dict[str, Any],
) -> dict[str, Any]:
    case_id = str(spec.get("case_id") or "")
    drafts = llm_output.get("packet_drafts", [])
    if not isinstance(drafts, list):
        drafts = []

    drafts_by_path: dict[str, dict[str, Any]] = {}
    for item in drafts:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        if path:
            drafts_by_path[path] = item

    packets: list[dict[str, Any]] = []
    packet_files: list[str] = []
    impacted_services: set[str] = set()
    for plan_item in build_packet_plan(spec):
        path = str(plan_item.get("path") or "")
        draft = drafts_by_path.get(path)
        if not draft:
            continue

        host_ip = str(plan_item.get("host_ip") or "")
        service = str(plan_item.get("service") or "")
        peer_hosts = [host for host in DEFAULT_HOSTS if host != host_ip]
        parse_bad_records = int(draft.get("parse_bad_records") or 0)
        raw_evidence = draft.get("evidence", [])
        if not isinstance(raw_evidence, list):
            raw_evidence = []
        evidence = _normalize_draft_evidence(
            case_id=case_id,
            host_ip=host_ip,
            service=service,
            evidence_rows=raw_evidence,
        )
        if not evidence:
            continue

        feature_summary, rule_summary, total_records = _feature_and_rule_summary(
            case_id=case_id,
            host_ip=host_ip,
            service=service,
            evidence=evidence,
            peer_hosts=peer_hosts,
            parse_bad_records=parse_bad_records,
        )
        payload = {
            "host_ip": host_ip,
            "service": service,
            "service_role": SERVICE_ROLE_HINTS[service],
            "feature_summary": feature_summary,
            "source_file": str(plan_item.get("source_file") or service_source_file(host_ip, service)),
            "record_count": total_records,
            "rule_summary": rule_summary,
            "evidence": evidence,
        }
        packets.append({"path": path, "payload": payload})
        packet_files.append(path)
        if host_ip != str(spec.get("primary_failed_host") or ""):
            impacted_services.add(service)

    manifest = build_mock_manifest(
        spec=spec,
        packet_files=packet_files,
        scenario_summary=str(llm_output.get("scenario_summary") or "").strip() or None,
        impacted_services=impacted_services,
    )
    return {"manifest": manifest, "packets": packets}


def build_mock_case_payload(spec: dict[str, Any]) -> dict[str, Any]:
    case_id = str(spec.get("case_id") or "")
    noise_tags = [str(item) for item in spec.get("noise_profile", [])]
    topology = build_topology(spec)
    services = services_for_spec(spec)

    packets: list[dict[str, Any]] = []
    packet_files: list[str] = []
    impacted_services: set[str] = set()

    for host_ip in topology["hosts"]:
        role = _host_role(host_ip=host_ip, spec=spec)
        peer_hosts = [host for host in topology["hosts"] if host != host_ip]
        parse_bad_records = 6 if str(spec.get("difficulty") or "") == "hard" else 0
        for service in services:
            evidence = _build_evidence_items(
                case_id=case_id,
                host_ip=host_ip,
                service=service,
                spec=spec,
                role=role,
                noise_tags=noise_tags if role != "primary" else noise_tags[:1],
            )
            if not evidence:
                continue
            feature_summary, rule_summary, total_records = _feature_and_rule_summary(
                case_id=case_id,
                host_ip=host_ip,
                service=service,
                evidence=evidence,
                peer_hosts=peer_hosts,
                parse_bad_records=parse_bad_records,
            )
            source_file = service_source_file(host_ip=host_ip, service=service)
            packet_rel = packet_rel_path(host_ip=host_ip, service=service)
            packets.append(
                {
                    "path": packet_rel,
                    "payload": {
                        "host_ip": host_ip,
                        "service": service,
                        "service_role": SERVICE_ROLE_HINTS[service],
                        "feature_summary": feature_summary,
                        "source_file": source_file,
                        "record_count": total_records,
                        "rule_summary": rule_summary,
                        "evidence": evidence,
                    },
                }
            )
            packet_files.append(packet_rel)
            if role != "primary":
                impacted_services.add(service)

    manifest = build_mock_manifest(
        spec=spec,
        packet_files=packet_files,
        scenario_summary=_render_case_summary(spec=spec, topology=topology),
        impacted_services=impacted_services,
    )
    return {"manifest": manifest, "packets": packets}


def materialize_mock_case(
    spec: dict[str, Any],
    spec_dir: Path,
    service_inputs_root: Path,
    prompt_root: Path,
    few_shot_examples: dict[str, Any],
) -> None:
    case_id = str(spec.get("case_id") or "")
    write_json(spec_dir / f"{case_id}.json", spec)

    case_payload = build_mock_case_payload(spec)
    case_root = service_inputs_root / case_id
    write_json(case_root / "manifest.json", case_payload["manifest"])
    for item in case_payload["packets"]:
        write_json(case_root / str(item["path"]), item["payload"])

    prompt_payload = build_mock_generation_prompt(
        spec=spec,
        topology=case_payload["manifest"]["topology"],
        few_shot_examples=few_shot_examples,
    )
    write_json(prompt_root / f"{case_id}.json", prompt_payload)


def build_experiment_configs(project_root: Path, specs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    baseline_path = (project_root / "experiments/baselines/real_baseline.json").as_posix()
    mock_root = project_root / "data/mock/service-inputs"
    real_root = project_root / "experiments/output/input-build"

    clean_ids = [item["case_id"] for item in specs if item.get("dataset_split") == "clean"]
    noise_ids = [item["case_id"] for item in specs if item.get("dataset_split") == "noise"]
    compound_ids = [
        item["case_id"] for item in specs if item.get("dataset_split") == "compound"
    ]
    representative_clean: list[str] = []
    for category in FAULT_CATEGORIES:
        selected = next(
            (
                item["case_id"]
                for item in specs
                if item.get("dataset_split") == "clean"
                and item.get("fault_category") == category
            ),
            None,
        )
        if selected:
            representative_clean.append(selected)

    def dataset_rows(case_ids: list[str], source: str) -> list[dict[str, Any]]:
        rows = []
        for case_id in case_ids:
            if source == "real":
                rows.append(
                    {
                        "dataset_id": case_id,
                        "source": "real",
                        "input_dir": (real_root / case_id).as_posix(),
                        "ground_truth_file": baseline_path,
                    }
                )
            else:
                rows.append(
                    {
                        "dataset_id": case_id,
                        "source": "mock",
                        "input_dir": (mock_root / case_id).as_posix(),
                    }
                )
        return rows

    model_variants = [
        {
            "id": "deepseek_chat",
            "label": "DeepSeek Chat",
            "model": "deepseek-chat",
            "env": {
                "DEEPSEEK_API_KEY": "${DEEPSEEK_API_KEY}",
                "DEEPSEEK_BASE_URL": "https://api.deepseek.com",
                "DEEPSEEK_MODEL": "deepseek-chat",
            },
        },
        {
            "id": "qwen2_5_7b_4bit_local",
            "label": "Qwen2.5-7B-Instruct 4-bit",
            "model": "Qwen/Qwen2.5-7B-Instruct",
            "env": {
                "DEEPSEEK_API_KEY": "EMPTY",
                "DEEPSEEK_BASE_URL": "${QWEN_4BIT_OPENAI_BASE_URL}",
                "DEEPSEEK_MODEL": "Qwen/Qwen2.5-7B-Instruct",
            },
        },
        {
            "id": "qwen2_5_7b_8bit_local",
            "label": "Qwen2.5-7B-Instruct 8-bit",
            "model": "Qwen/Qwen2.5-7B-Instruct",
            "env": {
                "DEEPSEEK_API_KEY": "EMPTY",
                "DEEPSEEK_BASE_URL": "${QWEN_8BIT_OPENAI_BASE_URL}",
                "DEEPSEEK_MODEL": "Qwen/Qwen2.5-7B-Instruct",
            },
        },
    ]
    context_variants = [
        {"id": "full_context", "mode": "passthrough"},
        {"id": "reduced_evidence", "mode": "evidence_limit", "evidence_limit": 4},
        {"id": "no_feature_summary", "mode": "strip_feature_summary"},
        {"id": "random_evidence_replace", "mode": "random_evidence_replace", "seed": 7},
    ]

    return {
        "e0_real_baseline.json": {
            "suite_id": "E0_real_baseline",
            "datasets": dataset_rows(list(REAL_EVENT_MANUAL_LABELS.keys()), "real"),
            "model_variants": [model_variants[0]],
            "context_variants": [context_variants[0]],
            "repeat_count": 1,
            "metrics": [
                "primary_failed_host_accuracy",
                "root_cause_category_accuracy",
                "token_usage",
                "latency_seconds",
            ],
            "output_dir": "experiments/output/stage2/E0",
        },
        "e1_clean_mock.json": {
            "suite_id": "E1_clean_mock_accuracy",
            "datasets": dataset_rows(clean_ids, "mock"),
            "model_variants": [model_variants[0]],
            "context_variants": [context_variants[0]],
            "repeat_count": 1,
            "metrics": [
                "primary_failed_host_accuracy",
                "root_cause_category_accuracy",
                "token_usage",
                "latency_seconds",
            ],
            "output_dir": "experiments/output/stage2/E1",
        },
        "e2_context_ablation.json": {
            "suite_id": "E2_context_ablation",
            "datasets": dataset_rows(representative_clean, "mock"),
            "model_variants": [model_variants[0]],
            "context_variants": context_variants,
            "repeat_count": 1,
            "metrics": [
                "primary_failed_host_accuracy",
                "root_cause_category_accuracy",
                "token_usage",
                "latency_seconds",
            ],
            "output_dir": "experiments/output/stage2/E2",
        },
        "e3_model_cost_compare.json": {
            "suite_id": "E3_model_cost_compare",
            "datasets": dataset_rows(list(REAL_EVENT_MANUAL_LABELS.keys()), "real")
            + dataset_rows(representative_clean, "mock"),
            "model_variants": model_variants,
            "context_variants": [context_variants[0]],
            "repeat_count": 1,
            "metrics": [
                "primary_failed_host_accuracy",
                "root_cause_category_accuracy",
                "token_usage",
                "latency_seconds",
                "gpu_memory_mb",
            ],
            "output_dir": "experiments/output/stage2/E3",
        },
        "e4_stability.json": {
            "suite_id": "E4_stability",
            "datasets": dataset_rows(list(REAL_EVENT_MANUAL_LABELS.keys()), "real")
            + dataset_rows(representative_clean, "mock"),
            "model_variants": [model_variants[0]],
            "context_variants": [context_variants[0]],
            "repeat_count": 5,
            "metrics": [
                "primary_failed_host_consistency",
                "root_cause_category_consistency",
                "evidence_ref_overlap",
                "token_usage",
            ],
            "output_dir": "experiments/output/stage2/E4",
        },
        "e5_robustness.json": {
            "suite_id": "E5_robustness",
            "datasets": dataset_rows(noise_ids + compound_ids, "mock"),
            "model_variants": [model_variants[0]],
            "context_variants": [context_variants[0]],
            "repeat_count": 1,
            "metrics": [
                "primary_failed_host_accuracy",
                "root_cause_category_accuracy",
                "token_usage",
                "latency_seconds",
            ],
            "output_dir": "experiments/output/stage2/E5",
        },
    }


def resolve_env_value(value: str, env: dict[str, str] | None = None) -> tuple[str | None, bool]:
    env_map = env or os.environ
    match = _ENV_PATTERN.match(value)
    if not match:
        return value, True
    env_name = match.group(1)
    resolved = env_map.get(env_name, "").strip()
    return (resolved if resolved else None), bool(resolved)


def load_ground_truth(
    dataset_id: str,
    dataset_source: str,
    input_dir: Path,
    baseline_file: Path | None = None,
) -> dict[str, Any]:
    if dataset_source == "real":
        if baseline_file is None or not baseline_file.exists():
            raise FileNotFoundError(
                f"Real baseline file not found for dataset {dataset_id}: {baseline_file}"
            )
        baseline = read_json(baseline_file)
        for item in baseline.get("events", []):
            if str(item.get("event_id") or "") != dataset_id:
                continue
            return {
                "mode": "real_regression",
                "expected_primary_failed_host": (
                    (item.get("expected_regression") or {}).get("primary_failed_host")
                ),
                "expected_root_cause_category": (
                    (item.get("expected_regression") or {}).get("root_cause_category")
                ),
                "manual_ground_truth": item.get("manual_ground_truth", {}),
            }
        raise KeyError(f"Dataset {dataset_id} not found in {baseline_file}")

    manifest = read_json(input_dir / "manifest.json")
    labels = manifest.get("labels", {})
    if not isinstance(labels, dict):
        labels = {}
    return {
        "mode": "mock_label",
        "expected_primary_failed_host": labels.get("primary_failed_host"),
        "expected_root_cause_category": labels.get("expected_root_cause_category"),
        "manual_ground_truth": labels,
    }


def validate_mock_case(
    spec: dict[str, Any],
    case_root: Path,
    prompt_path: Path | None = None,
) -> list[str]:
    errors: list[str] = []
    case_id = str(spec.get("case_id") or "")
    manifest_path = case_root / "manifest.json"
    if not manifest_path.exists():
        return [f"{case_id}: manifest.json missing"]

    manifest = read_json(manifest_path)
    required_manifest_keys = {
        "case_id",
        "source",
        "scenario_summary",
        "labels",
        "noise_tags",
        "topology",
        "acceptance_checks",
        "packet_files",
    }
    missing = sorted(required_manifest_keys - set(manifest.keys()))
    if missing:
        errors.append(f"{case_id}: manifest missing keys {missing}")

    if manifest.get("case_id") != case_id:
        errors.append(f"{case_id}: manifest case_id mismatch")
    if manifest.get("source") != "mock":
        errors.append(f"{case_id}: manifest source should be 'mock'")

    labels = manifest.get("labels", {})
    if not isinstance(labels, dict):
        labels = {}
        errors.append(f"{case_id}: labels must be an object")

    topology = manifest.get("topology", {})
    topology_hosts = set(topology.get("hosts", [])) if isinstance(topology, dict) else set()
    if not topology_hosts:
        errors.append(f"{case_id}: topology hosts missing")

    packet_files = manifest.get("packet_files", [])
    if not isinstance(packet_files, list) or not packet_files:
        errors.append(f"{case_id}: packet_files missing or empty")
        packet_files = []

    declared_services = set(labels.get("expected_impacted_services", []))
    if str(labels.get("primary_failed_host") or "") != str(spec.get("primary_failed_host") or ""):
        errors.append(f"{case_id}: primary_failed_host mismatch between spec and manifest")
    if str(labels.get("expected_root_cause_category") or "") != str(
        spec.get("expected_root_cause_category") or ""
    ):
        errors.append(
            f"{case_id}: expected_root_cause_category mismatch between spec and manifest"
        )

    noise_tags = set(manifest.get("noise_tags", []))
    if str(spec.get("fault_category") or "") in noise_tags:
        errors.append(f"{case_id}: noise tags should not contain the primary fault category")

    for rel_text in packet_files:
        packet_path = case_root / str(rel_text)
        if not packet_path.exists():
            errors.append(f"{case_id}: packet file missing {rel_text}")
            continue
        payload = read_json(packet_path)
        host_ip = str(payload.get("host_ip") or "")
        service = str(payload.get("service") or "")
        source_file = str(payload.get("source_file") or "")
        if host_ip not in topology_hosts:
            errors.append(f"{case_id}: packet host {host_ip} not present in topology")
        if service not in SERVICE_ROLE_HINTS:
            errors.append(f"{case_id}: unknown service {service}")
        if not source_file.startswith(f"{host_ip}/{service}/"):
            errors.append(f"{case_id}: source_file mismatch for {rel_text}")

        evidence = payload.get("evidence", [])
        if not isinstance(evidence, list) or not evidence:
            errors.append(f"{case_id}: evidence missing for {rel_text}")
            continue
        for item in evidence:
            if not isinstance(item, dict):
                errors.append(f"{case_id}: evidence item must be an object in {rel_text}")
                continue
            if str(item.get("source_file") or "") != source_file:
                errors.append(f"{case_id}: evidence source_file mismatch in {rel_text}")
            line_no = item.get("line_no")
            if not isinstance(line_no, int):
                errors.append(f"{case_id}: evidence line_no must be int in {rel_text}")
            if not str(item.get("timestamp") or "").strip():
                errors.append(f"{case_id}: evidence timestamp missing in {rel_text}")

    if not topology_hosts.issuperset(set(labels.get("expected_impacted_hosts", []))):
        errors.append(f"{case_id}: impacted hosts are not a subset of topology hosts")
    if not set(allowed_services()).issuperset(declared_services):
        errors.append(f"{case_id}: impacted services contain unknown entries")

    if prompt_path is not None and not prompt_path.exists():
        errors.append(f"{case_id}: prompt file missing")

    return errors


def flatten_evidence_refs(event_diagnosis_payload: dict[str, Any]) -> list[str]:
    llm = event_diagnosis_payload.get("llm", {})
    llm_output = llm.get("llm_output", {}) if isinstance(llm, dict) else {}
    event_diag = (
        llm_output.get("event_diagnosis", {}) if isinstance(llm_output, dict) else {}
    )
    if not isinstance(event_diag, dict):
        return []

    refs: list[str] = []
    for cause in event_diag.get("suspected_root_causes", []):
        if not isinstance(cause, dict):
            continue
        for ref in cause.get("evidence_refs", []):
            text = str(ref).strip()
            if text:
                refs.append(text)

    seen: set[str] = set()
    deduped: list[str] = []
    for ref in refs:
        if ref in seen:
            continue
        seen.add(ref)
        deduped.append(ref)
    return deduped
