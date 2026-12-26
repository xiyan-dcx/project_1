"""Filesystem boundaries and the read-only catalog used by the web API."""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import quote


EVENT_STATUS_STORE = "experiments/output/event-status.json"
EVENT_STATUSES = ("open", "acknowledged", "resolved")


class UnsafePath(ValueError):
    """A requested path is not an ordinary file inside this project."""


def validate_identifier(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", value):
        raise ValueError("Invalid event identifier")
    if ".." in value:
        raise ValueError("Invalid event identifier")
    return value


class ProjectFiles:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, relative: str | Path) -> Path:
        text = str(relative)
        if not text or "\\" in text or "\x00" in text:
            raise UnsafePath("Invalid project path")
        candidate = Path(text)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise UnsafePath("Path must stay inside the project")
        current = self.root
        for part in candidate.parts:
            current = current / part
            # Reject even internal aliases: writes must not affect another run.
            if current.is_symlink():
                raise UnsafePath("Symbolic links are not allowed")
        try:
            current.resolve().relative_to(self.root)
        except (ValueError, RuntimeError) as error:
            raise UnsafePath("Path must stay inside the project") from error
        return current

    def validate_tree(self, relative: str | Path) -> Path:
        target = self.path(relative)
        if target.is_dir():
            for directory, directory_names, file_names in os.walk(target, followlinks=False):
                for name in directory_names + file_names:
                    self.path((Path(directory) / name).relative_to(self.root))
        return target

    def read_json(self, relative: str | Path) -> dict:
        with self.path(relative).open(encoding="utf-8") as stream:
            payload = json.load(stream)
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object")
        return payload

    def write_json(self, relative: str | Path, payload: dict) -> None:
        """Replace a JSON file atomically so readers never see a partial write."""
        target = self.path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, target)


def read_event_statuses(files: ProjectFiles) -> dict[str, dict]:
    """Handling state of main events; a missing or unreadable store means every event is open."""
    try:
        target = files.path(EVENT_STATUS_STORE)
        payload = json.loads(target.read_text(encoding="utf-8")) if target.is_file() else {}
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {event_id: entry for event_id, entry in payload.items()
            if isinstance(entry, dict) and entry.get("status") in EVENT_STATUSES}


def parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    # Pipeline timestamps are naive server-local times; align any aware value with them.
    return moment.astimezone().replace(tzinfo=None) if moment.tzinfo else moment


class EventCatalog:
    """Never follows historical absolute paths embedded in model artifacts."""

    def __init__(self, files: ProjectFiles):
        self.files = files
        self.warnings: list[str] = []
        self.resources: set[str] = set()
        self.baseline_events: set[str] = set()
        self.statuses: dict[str, dict] = {}

    def warn(self, relative: Path | str) -> None:
        message = f"Skipped unreadable or invalid artifact: {relative}"
        if message not in self.warnings:
            self.warnings.append(message)

    def children(self, relative: Path | str) -> list[Path]:
        try:
            target = self.files.path(relative)
            if not target.exists():
                return []
            directories = []
            for child in sorted(target.iterdir()):
                child_relative = child.relative_to(self.files.root)
                try:
                    self.files.path(child_relative)
                    if child.is_dir() and not child.name.startswith("."):
                        directories.append(child_relative)
                except (OSError, ValueError):
                    self.warn(child_relative)
            return directories
        except (OSError, ValueError):
            self.warn(relative)
            return []

    def read_optional(self, relative: Path | str) -> dict:
        try:
            if not self.files.path(relative).exists():
                return {}
            return self.files.read_json(relative)
        except (OSError, ValueError):
            self.warn(relative)
            return {}

    def add_resource(self, relative: Path) -> str | None:
        try:
            if not self.files.path(relative).is_file():
                return None
            self.resources.add(relative.as_posix())
            return "/" + quote(relative.as_posix(), safe="/")
        except (OSError, ValueError):
            self.warn(relative)
            return None

    def source_for(self, event_id: str, payload: dict, metadata: dict) -> str:
        context = payload.get("input_context", {})
        if not isinstance(context, dict):
            context = {}
        for source in (metadata.get("dataset_source"), payload.get("source"), context.get("source")):
            if source in ("real", "mock"):
                return source
        # Historical cases can outlive their current specs. Their embedded input
        # location is provenance only: never open or expose that absolute path.
        input_directory = context.get("input_dir")
        if isinstance(input_directory, str):
            normalized_input = input_directory.replace("\\", "/").rstrip("/")
            if normalized_input.endswith(f"/data/mock/service-inputs/{event_id}"):
                return "mock"
        try:
            raw_exists = self.files.path(f"data/raw/dbsLogs/{event_id}").is_dir()
        except (OSError, ValueError):
            raw_exists = False
        if raw_exists or event_id in self.baseline_events:
            return "real"
        manifest = self.read_optional(Path("data/mock/service-inputs") / event_id / "manifest.json")
        if manifest.get("source") == "mock":
            return "mock"
        specification = self.read_optional(Path("data/mock/specs") / f"{event_id}.json")
        if specification.get("case_id") == event_id:
            return "mock"
        return "unknown"

    def make_record(self, diagnosis_file: Path, event_id: str, run_root: Path,
                    suite: str | None = None, run_id: str | None = None,
                    metadata: dict | None = None, flattened: bool = False) -> dict | None:
        try:
            validate_identifier(event_id)
            payload = self.files.read_json(diagnosis_file)
            diagnosis = payload["llm"]["llm_output"]["event_diagnosis"]
            if not isinstance(diagnosis, dict) or not diagnosis:
                raise ValueError("Missing event diagnosis")
            final_diagnosis = diagnosis.get("final_diagnosis", {})
            if not isinstance(final_diagnosis, dict):
                raise ValueError("Invalid final diagnosis")
        except (OSError, ValueError, KeyError, TypeError):
            self.warn(diagnosis_file)
            return None

        diagnosis_url = self.add_resource(diagnosis_file)
        if diagnosis_url is None:
            return None
        report_url = self.add_resource(diagnosis_file.with_suffix(".md"))
        run_report = diagnosis_file.parent / "run_report.json"
        if self.read_optional(run_report):
            self.add_resource(run_report)

        host_root = run_root / "device-analysis" / event_id
        if flattened:
            # Older runs put hosts directly inside device-analysis. Only use
            # this layout when the event itself is flat, never for nested runs.
            try:
                if not self.files.path(host_root).is_dir():
                    host_root = run_root / "device-analysis"
            except (OSError, ValueError):
                self.warn(host_root)
        hosts = []
        for host_directory in self.children(host_root):
            analysis_file = host_directory / "device_analysis.json"
            analysis = self.read_optional(analysis_file)
            if not analysis:
                continue
            host_ip = analysis.get("host_ip", host_directory.name)
            if not isinstance(host_ip, str) or host_ip != host_directory.name:
                self.warn(analysis_file)
                continue
            analysis_url = self.add_resource(analysis_file)
            if analysis_url:
                hosts.append({"host_ip": host_ip, "analysis_url": analysis_url})

        is_main = suite is None
        try:
            raw_exists = self.files.path(f"data/raw/dbsLogs/{event_id}").is_dir()
        except (OSError, ValueError):
            raw_exists = False

        def text(value: object) -> str:
            return str(value) if isinstance(value, (str, int, float)) else ""

        # The incident happened when the logs end; the diagnosis may have run months later.
        log_end = None
        features = payload.get("host_temporal_features")
        for host_features in (features.values() if isinstance(features, dict) else []):
            moment = parse_timestamp(host_features.get("last_seen_ts") if isinstance(host_features, dict) else None)
            if moment and (log_end is None or moment > log_end):
                log_end = moment
        occurred_at = log_end.isoformat(timespec="seconds") if log_end else text(payload.get("generated_at"))

        impacted_hosts: list[str] = []
        for finding in [*self.findings(diagnosis, "suspected_root_causes"), *self.findings(diagnosis, "fault_propagation")]:
            for host in finding.get("impacted_hosts") if isinstance(finding.get("impacted_hosts"), list) else []:
                # Models write placeholders such as "unknown_host" when a log line names no machine.
                if isinstance(host, str) and host and not host.startswith("unknown") and host not in impacted_hosts:
                    impacted_hosts.append(host)

        status = self.statuses.get(event_id, {}) if is_main else {}
        return {
            "record_id": hashlib.sha256(diagnosis_file.as_posix().encode()).hexdigest(),
            "event_id": event_id,
            "source": self.source_for(event_id, payload, metadata or {}),
            "suite": suite,
            "run_id": run_id,
            "generated_at": text(payload.get("generated_at")),
            "occurred_at": occurred_at,
            "occurred_at_estimated": log_end is None,
            "primary_failed_host": text(diagnosis.get("primary_failed_host")),
            "root_cause_category": text(final_diagnosis.get("root_cause_category")),
            "confidence": text(final_diagnosis.get("confidence")),
            "overall_severity": text(diagnosis.get("overall_severity")),
            "summary": text(diagnosis.get("executive_summary") or final_diagnosis.get("statement")),
            "diagnosis_url": diagnosis_url,
            "report_url": report_url,
            "hosts": hosts,
            "impacted_hosts": impacted_hosts,
            # Experiment records describe test runs, not incidents, so they have no handling state.
            "status": status.get("status", "open") if is_main else None,
            "status_updated_at": status.get("updated_at") if is_main else None,
            "resolved_at": status.get("resolved_at") if is_main else None,
            "capabilities": {"delete": is_main, "diagnose": is_main and raw_exists, "scheduling": is_main,
                             "status": is_main},
        }

    @staticmethod
    def findings(diagnosis: dict, field: str) -> list[dict]:
        entries = diagnosis.get(field)
        return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []

    def discover(self) -> list[dict]:
        baseline = self.read_optional("experiments/baselines/real_baseline.json")
        baseline_rows = baseline.get("events", [])
        if isinstance(baseline_rows, list):
            self.baseline_events = {row["event_id"] for row in baseline_rows
                                    if isinstance(row, dict) and isinstance(row.get("event_id"), str)}
        self.statuses = read_event_statuses(self.files)
        records = []
        output_root = Path("experiments/output")
        for event_directory in self.children(output_root / "event-diagnosis"):
            diagnosis_file = event_directory / "event_diagnosis.json"
            record = self.make_record(diagnosis_file, event_directory.name, output_root)
            if record:
                records.append(record)
        for suite_directory in self.children(output_root / "stage2"):
            run_metadata = {}
            for filename, collection in (("suite_summary.json", "runs"), ("run_plan.json", "planned_runs")):
                metadata_rows = self.read_optional(suite_directory / filename).get(collection, [])
                if isinstance(metadata_rows, list):
                    for row in metadata_rows:
                        if isinstance(row, dict) and isinstance(row.get("run_id"), str):
                            run_metadata[row["run_id"]] = row
            for run_directory in self.children(suite_directory):
                metadata = run_metadata.get(run_directory.name, {})
                event_root = run_directory / "event-diagnosis"
                for event_directory in self.children(event_root):
                    record = self.make_record(event_directory / "event_diagnosis.json", event_directory.name,
                                              run_directory, suite_directory.name, run_directory.name, metadata)
                    if record:
                        records.append(record)
                # Both old flat variants are explicit, same-run layouts.
                for diagnosis_file in (event_root / "event_diagnosis.json", run_directory / "event_diagnosis.json"):
                    try:
                        if not self.files.path(diagnosis_file).is_file():
                            continue
                    except (OSError, ValueError):
                        self.warn(diagnosis_file)
                        continue
                    event_id = metadata.get("dataset_id") or run_directory.name.split("__", 1)[0]
                    record = self.make_record(diagnosis_file, event_id, run_directory,
                                              suite_directory.name, run_directory.name, metadata, flattened=True)
                    if record:
                        records.append(record)
        return sorted(records, key=lambda record: (record["generated_at"], record["record_id"]), reverse=True)


def _tally(runs: list[dict], expected: str, match: str) -> dict[str, int]:
    """Count only runs that carry a ground-truth label for this field."""
    labelled = [run["score"] for run in runs
                if isinstance(run.get("score"), dict) and run["score"].get(expected)]
    return {"correct": sum(1 for score in labelled if score.get(match) is True), "total": len(labelled)}


def evaluation_summary(files: ProjectFiles) -> dict:
    """Offline diagnosis accuracy from the scored Stage2 suites (runs with ground-truth labels)."""
    catalog = EventCatalog(files)
    suites = []
    for suite_directory in catalog.children(Path("experiments/output/stage2")):
        summary = catalog.read_optional(suite_directory / "suite_summary.json")
        runs = [run for run in summary.get("runs", []) if isinstance(run, dict)] \
            if isinstance(summary.get("runs"), list) else []
        root_cause = _tally(runs, "expected_root_cause_category", "root_cause_category_match")
        primary_host = _tally(runs, "expected_primary_failed_host", "primary_failed_host_match")
        if not root_cause["total"] and not primary_host["total"]:
            continue
        sources = sorted({run.get("dataset_source") for run in runs
                          if isinstance(run.get("dataset_source"), str)})
        suites.append({
            "suite": suite_directory.name,
            "suite_id": summary.get("suite_id") if isinstance(summary.get("suite_id"), str) else suite_directory.name,
            "generated_at": summary.get("generated_at") if isinstance(summary.get("generated_at"), str) else None,
            "sources": sources,
            "root_cause": root_cause,
            "primary_host": primary_host,
        })
    total = {
        field: {key: sum(suite[field][key] for suite in suites) for key in ("correct", "total")}
        for field in ("root_cause", "primary_host")
    }
    return {"suites": suites, "total": total, "warnings": catalog.warnings}
