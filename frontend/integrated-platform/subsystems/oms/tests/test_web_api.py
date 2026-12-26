"""Web regressions use temporary copies and mocked workers, never live models."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from httpx import Request, Response
from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, RateLimitError

from api_server import create_app, pipeline_commands
from diagnosis.openai_config import load_deepseek_config
from serve_all import register_static_routes


class WebApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.application = create_app(self.root)
        self.application.config["TESTING"] = True
        register_static_routes(self.application, "/")
        self.client = self.application.test_client()

    def write(self, relative: str | Path, content: object) -> Path:
        destination = self.root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return destination

    def diagnosis(self, event_id="same_event", run_root="experiments/output", host="10.0.0.1", flattened=False):
        root = Path(run_root)
        event_directory = root / "event-diagnosis"
        host_directory = root / "device-analysis"
        if not flattened:
            event_directory /= event_id
            host_directory /= event_id
        payload = {
            "generated_at": "2026-09-17T12:00:00",
            "device_analysis_dir": "/old-copy/experiments/output/device-analysis/same_event",
            "llm": {"llm_output": {"event_diagnosis": {
                "primary_failed_host": host, "overall_severity": "high", "executive_summary": run_root,
                "final_diagnosis": {"root_cause_category": "service_process_failure", "confidence": "high"},
            }}},
        }
        diagnosis_file = self.write(event_directory / "event_diagnosis.json", payload)
        self.write(event_directory / "event_diagnosis.md", f"# {run_root}")
        self.write(event_directory / "run_report.json", {"usage": {"total_tokens": 10}})
        self.write(host_directory / host / "device_analysis.json", {"host_ip": host, "marker": run_root})
        return diagnosis_file

    def records(self):
        response = self.client.get("/api/events")
        self.assertEqual(response.status_code, 200)
        return response.get_json()

    def prepare_pipeline(self, event_id="same_event"):
        self.write(f"data/raw/dbsLogs/{event_id}/host/service/log.txt", "fixture")
        for _, command, _ in pipeline_commands(event_id):
            self.write(command[0], "# fixture; never executed\n")
        (self.root / "diagnosis").mkdir(exist_ok=True)

    def test_catalog_isolates_main_nested_and_flat_runs(self):
        self.diagnosis()
        self.diagnosis(run_root="experiments/output/stage2/E1/same_event__first", host="10.0.0.2")
        self.diagnosis(run_root="experiments/output/stage2/E1/same_event__second", host="10.0.0.3")
        self.diagnosis(run_root="experiments/output/stage2/E1/same_event__flat", host="10.0.0.4", flattened=True)
        self.write("data/raw/dbsLogs/same_event/log.txt", "raw")
        self.write("experiments/output/stage2/E1/run_plan.json", {"planned_runs": [
            {"run_id": "same_event__first", "dataset_id": "same_event", "dataset_source": "real"},
            {"run_id": "same_event__second", "dataset_id": "same_event", "dataset_source": "mock"},
        ]})
        records = self.records()["events"]
        self.assertEqual(len(records), 4)
        self.assertEqual(len({record["record_id"] for record in records}), 4)
        self.assertEqual([record["record_id"] for record in records],
                         [record["record_id"] for record in self.records()["events"]])
        expected_fields = {"record_id", "event_id", "source", "suite", "run_id", "generated_at",
                           "primary_failed_host", "root_cause_category", "confidence", "overall_severity",
                           "summary", "diagnosis_url", "report_url", "hosts", "capabilities",
                           "occurred_at", "occurred_at_estimated", "impacted_hosts",
                           "status", "status_updated_at", "resolved_at"}
        for record in records:
            self.assertEqual(set(record), expected_fields)
            self.assertEqual(record["hosts"][0]["host_ip"], record["primary_failed_host"])
            with self.client.get(record["hosts"][0]["analysis_url"]) as host_response:
                self.assertEqual(host_response.get_json()["marker"], record["summary"])
            with self.client.get(record["report_url"]) as report_response:
                self.assertIn(record["summary"], report_response.get_data(as_text=True))
            if record["suite"]:
                self.assertEqual(record["capabilities"], {"delete": False, "diagnose": False, "scheduling": False, "status": False})
            else:
                self.assertEqual(record["capabilities"], {"delete": True, "diagnose": True, "scheduling": True, "status": True})
        source_by_run = {record["run_id"]: record["source"] for record in records}
        self.assertEqual(source_by_run["same_event__first"], "real")
        self.assertEqual(source_by_run["same_event__second"], "mock")

    def test_missing_run_artifacts_never_fall_back_to_main(self):
        self.diagnosis()
        stage_file = self.diagnosis(run_root="experiments/output/stage2/E0/same_event__missing")
        stage_file.with_suffix(".md").unlink()
        stage_host = stage_file.parents[2] / "device-analysis/same_event/10.0.0.1/device_analysis.json"
        stage_host.unlink()
        stage_record = next(record for record in self.records()["events"] if record["suite"])
        self.assertIsNone(stage_record["report_url"])
        self.assertEqual(stage_record["hosts"], [])
        self.assertEqual(self.client.get("/" + stage_host.relative_to(self.root).as_posix()).status_code, 404)
        self.assertEqual(self.client.get("/" + stage_file.with_suffix(".md").relative_to(self.root).as_posix()).status_code, 404)

    def test_legacy_run_root_artifacts_keep_their_own_provenance(self):
        run_root = "experiments/output/stage2/E1/archived_case__run"
        diagnosis_file = self.diagnosis(event_id="archived_case", run_root=run_root, flattened=True)
        payload = json.loads(diagnosis_file.read_text())
        payload["input_context"] = {"input_dir": "/old/project/data/mock/service-inputs/archived_case"}
        self.write(Path(run_root) / "event_diagnosis.json", payload)
        diagnosis_file.unlink()
        record = self.records()["events"][0]
        self.assertEqual(record["event_id"], "archived_case")
        self.assertEqual(record["source"], "mock")
        self.assertEqual(record["diagnosis_url"], "/" + run_root + "/event_diagnosis.json")
        self.assertIsNone(record["report_url"])
        self.assertEqual(len(record["hosts"]), 1)

    def test_malformed_records_and_host_artifacts_are_skipped(self):
        self.diagnosis()
        self.write("experiments/output/event-diagnosis/bad/event_diagnosis.json", "{broken")
        self.write("experiments/output/event-diagnosis/array/event_diagnosis.json", [])
        self.write("experiments/output/event-diagnosis/wrong/event_diagnosis.json", {"llm": []})
        self.write("experiments/output/device-analysis/same_event/bad/device_analysis.json", "not JSON")
        result = self.records()
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(len(result["warnings"]), 4)
        self.assertEqual(len(result["events"][0]["hosts"]), 1)
        self.assertFalse(result["events"][0]["capabilities"]["diagnose"])
        self.assertEqual(result["events"][0]["source"], "unknown")

    def test_baseline_and_mock_metadata_classify_without_suite_guessing(self):
        self.diagnosis(event_id="real_case", run_root="experiments/output/stage2/E1/real_case__run")
        self.diagnosis(event_id="mock_case", run_root="experiments/output/stage2/E0/mock_case__run")
        self.write("experiments/baselines/real_baseline.json", {"events": [{"event_id": "real_case"}]})
        self.write("data/mock/specs/mock_case.json", {"case_id": "mock_case"})
        self.assertEqual({record["event_id"]: record["source"] for record in self.records()["events"]},
                         {"real_case": "real", "mock_case": "mock"})

    def test_arbitrary_files_directory_indexes_and_missing_assets_are_not_served(self):
        self.write("dist/index.html", "<html>Vue application</html>")
        for relative in (".env", "config.json", "api_server.py", "data/raw/dbsLogs/secret.txt",
                         "experiments/output/secret.json", "dist/private.py", ".venv/pyvenv.cfg"):
            self.write(relative, "secret")
            response = self.client.get("/" + relative)
            self.assertEqual(response.status_code, 404, relative)
            self.assertNotIn(b"secret", response.data)
        for url in ("/api/not-found", "/experiments/output/", "/unknown", "/assets/missing.js",
                    "/experiments/output/event-diagnosis/missing/event_diagnosis.json"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404, url)
            self.assertNotIn(b"Vue application", response.data)

    def test_spa_only_serves_known_routes_and_built_assets(self):
        self.write("dist/index.html", "<html>Vue application</html>")
        self.write("dist/assets/app.js", "console.log('built')")
        for url in ("/overview", "/diagnosis", "/diagnosis/stable-record", "/events", "/settings"):
            with self.client.get(url) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"Vue application", response.data)
        self.assertEqual(self.client.get("/").location, "/overview")
        self.assertEqual(self.client.get("/diagnosis_viewer.html").location, "/overview")
        with self.client.get("/assets/app.js") as response:
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/diagnosis/record/extra").status_code, 404)

    def test_subpath_spa_keeps_api_and_result_urls_at_root(self):
        self.write("dist/index.html", "<html>Vue application</html>")
        self.diagnosis()
        application = create_app(self.root)
        register_static_routes(application, "/oms/")
        client = application.test_client()
        with client.get("/oms/diagnosis/record") as response:
            self.assertEqual(response.status_code, 200)
        self.assertEqual(client.get("/diagnosis").status_code, 404)
        self.assertEqual(client.get("/").location, "/oms/overview")
        self.assertEqual(client.get("/oms").location, "/oms/overview")
        self.assertEqual(client.get("/diagnosis_viewer.html").location, "/oms/overview")
        self.assertEqual(client.get("/api/events").status_code, 200)
        self.assertEqual(client.get("/oms/api/events").status_code, 404)
        result = client.get("/api/events").get_json()["events"][0]
        with client.get(result["diagnosis_url"]) as response:
            self.assertEqual(response.status_code, 200)

    def test_symlink_discovery_resources_and_build_assets_are_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            outside_root = Path(outside)
            (outside_root / "event_diagnosis.json").write_text("secret")
            output_root = self.root / "experiments/output/event-diagnosis"
            output_root.mkdir(parents=True)
            (output_root / "escaped").symlink_to(outside_root, target_is_directory=True)
            result = self.records()
            self.assertEqual(result["events"], [])
            self.assertTrue(result["warnings"])
            self.assertEqual(self.client.get("/experiments/output/event-diagnosis/escaped/event_diagnosis.json").status_code, 403)
            (self.root / "dist").symlink_to(outside_root, target_is_directory=True)
            self.assertEqual(self.client.get("/diagnosis").status_code, 403)

    def test_traversal_and_invalid_identifiers_are_rejected(self):
        for event_id in ("../outside", "/absolute", "bad\\name", "bad\nname", "bad..name", None, 2):
            with self.subTest(event_id=event_id):
                response = self.client.post("/api/run-diagnosis", json={"event_ids": [event_id]})
                self.assertEqual(response.status_code, 400)
        for log_path in ("../OMS", "/tmp", "data/raw/../../outside", "data\\raw"):
            response = self.client.post("/api/scan-new-logs", json={"log_path": log_path})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.delete("/api/event/..").status_code, 400)
        self.assertEqual(self.client.get("/experiments/output/%2e%2e/%2e%2e/.env").status_code, 403)

    def test_delete_preflights_all_targets_before_side_effects(self):
        first_output = self.write("experiments/output/parse/parsed/same_event/keep.txt", "keep")
        with tempfile.TemporaryDirectory() as outside:
            directory = self.root / "experiments/output/event-diagnosis"
            directory.mkdir(parents=True)
            (directory / "same_event").symlink_to(outside, target_is_directory=True)
            self.assertEqual(self.client.delete("/api/event/same_event").status_code, 400)
            self.assertTrue(first_output.exists())
            self.assertEqual(self.client.delete("/api/events").status_code, 400)
            self.assertTrue(first_output.exists())

    def test_clear_preserves_stage2_and_raw_logs(self):
        main = self.diagnosis()
        stage = self.diagnosis(run_root="experiments/output/stage2/E0/same_event__run")
        raw = self.write("data/raw/dbsLogs/same_event/log.txt", "raw")
        self.assertEqual(self.client.delete("/api/events").status_code, 200)
        self.assertFalse(main.exists())
        self.assertTrue(stage.exists())
        self.assertTrue(raw.exists())

    def test_explicit_stage_record_cannot_mutate_same_id_main(self):
        main = self.diagnosis()
        self.diagnosis(run_root="experiments/output/stage2/E0/same_event__run")
        record = next(record for record in self.records()["events"] if record["suite"])
        payload = {"event_id": "same_event", "event_ids": ["same_event"], "record_id": record["record_id"]}
        self.assertEqual(self.client.delete("/api/event/same_event", json=payload).status_code, 403)
        self.assertEqual(self.client.post("/api/scheduling-advice", json=payload).status_code, 403)
        self.assertEqual(self.client.post("/api/run-diagnosis", json=payload).status_code, 403)
        self.assertTrue(main.exists())

    def test_records_carry_incident_time_impacted_hosts_and_open_status(self):
        diagnosis_file = self.diagnosis()
        payload = json.loads(diagnosis_file.read_text(encoding="utf-8"))
        payload["host_temporal_features"] = {
            "10.0.0.1": {"last_seen_ts": "2026-01-28T14:00:10"},
            "10.0.0.2": {"last_seen_ts": "2026-01-28T14:02:03"},
            "10.0.0.3": {"last_seen_ts": "not a time"},
        }
        payload["llm"]["llm_output"]["event_diagnosis"]["suspected_root_causes"] = [
            {"impacted_hosts": ["10.0.0.1", "unknown_host", "10.0.0.2"]}, "free text cause"]
        payload["llm"]["llm_output"]["event_diagnosis"]["fault_propagation"] = [{"impacted_hosts": ["10.0.0.2", 7]}]
        diagnosis_file.write_text(json.dumps(payload), encoding="utf-8")
        self.diagnosis(run_root="experiments/output/stage2/E0/same_event__run")
        main, stage = sorted(self.records()["events"], key=lambda record: record["suite"] is not None)
        self.assertEqual(main["occurred_at"], "2026-01-28T14:02:03")
        self.assertFalse(main["occurred_at_estimated"])
        self.assertEqual(main["impacted_hosts"], ["10.0.0.1", "10.0.0.2"])
        self.assertEqual((main["status"], main["resolved_at"]), ("open", None))
        self.assertTrue(main["capabilities"]["status"])
        # Without log timestamps the diagnosis time stands in, and says so.
        self.assertEqual(stage["occurred_at"], "2026-09-17T12:00:00")
        self.assertTrue(stage["occurred_at_estimated"])
        self.assertIsNone(stage["status"])
        self.assertFalse(stage["capabilities"]["status"])

    def test_evaluation_counts_only_labelled_runs_per_suite(self):
        empty = self.client.get("/api/evaluation").get_json()
        self.assertEqual((empty["suites"], empty["total"]["root_cause"]), ([], {"correct": 0, "total": 0}))

        def run(run_id, source, category_match, host_match="unlabelled"):
            score = {"expected_root_cause_category": "storage_or_disk_failure", "root_cause_category_match": category_match}
            if host_match != "unlabelled":
                score.update(expected_primary_failed_host="10.0.3.12", primary_failed_host_match=host_match)
            return {"run_id": run_id, "dataset_source": source, "score": score}

        self.write("experiments/output/stage2/E0/suite_summary.json", {
            "suite_id": "E0_real_baseline", "generated_at": "2026-04-21T04:29:46",
            "runs": [run("a", "real", True, True), run("b", "real", False, True),
                     {"run_id": "c", "score": {"expected_root_cause_category": "", "root_cause_category_match": True}},
                     "malformed"],
        })
        # A truthy non-boolean match is not proof of a correct answer.
        self.write("experiments/output/stage2/E1/suite_summary.json", {"runs": [run("d", "mock", True, "yes")]})
        self.write("experiments/output/stage2/E2/suite_summary.json", {"runs": [{"run_id": "e", "score": {}}]})
        self.write("experiments/output/stage2/E3/suite_summary.json", "{not json")
        payload = self.client.get("/api/evaluation").get_json()
        self.assertEqual([suite["suite"] for suite in payload["suites"]], ["E0", "E1"])
        self.assertEqual(payload["suites"][0], {
            "suite": "E0", "suite_id": "E0_real_baseline", "generated_at": "2026-04-21T04:29:46", "sources": ["real"],
            "root_cause": {"correct": 1, "total": 2}, "primary_host": {"correct": 2, "total": 2},
        })
        self.assertEqual(payload["suites"][1]["primary_host"], {"correct": 0, "total": 1})
        self.assertEqual(payload["total"], {"root_cause": {"correct": 2, "total": 3}, "primary_host": {"correct": 2, "total": 3}})
        self.assertTrue(any("E3" in warning for warning in payload["warnings"]))

    def test_event_status_lifecycle_keeps_recovery_time(self):
        self.diagnosis()
        url = "/api/event/same_event/status"
        self.assertEqual(self.client.post(url, json={"status": "acknowledged"}).get_json()["event_status"]["resolved_at"], None)
        resolved = self.client.post(url, json={"status": "resolved"}).get_json()["event_status"]
        self.assertEqual(resolved["status"], "resolved")
        self.assertIsNotNone(resolved["resolved_at"])
        with patch("api_server.datetime") as clock:
            clock.now.return_value.isoformat.return_value = "2099-01-01T00:00:00"
            again = self.client.post(url, json={"status": "resolved"}).get_json()["event_status"]
        self.assertEqual(again["resolved_at"], resolved["resolved_at"])
        record = self.records()["events"][0]
        self.assertEqual((record["status"], record["resolved_at"]), ("resolved", resolved["resolved_at"]))
        reopened = self.client.post(url, json={"status": "open"}).get_json()["event_status"]
        self.assertIsNone(reopened["resolved_at"])
        self.assertEqual(self.client.post(url, json={"status": "closed"}).status_code, 400)
        self.assertEqual(self.client.post(url, json=[]).status_code, 400)
        self.assertEqual(self.client.post("/api/event/missing/status", json={"status": "open"}).status_code, 404)

    def test_event_status_is_removed_with_outputs_and_never_set_on_stage_records(self):
        self.diagnosis()
        self.diagnosis(run_root="experiments/output/stage2/E0/same_event__run")
        stage = next(record for record in self.records()["events"] if record["suite"])
        self.assertEqual(self.client.post("/api/event/same_event/status",
                                          json={"status": "resolved", "record_id": stage["record_id"]}).status_code, 403)
        self.client.post("/api/event/same_event/status", json={"status": "resolved"})
        store = self.root / "experiments/output/event-status.json"
        self.assertIn("same_event", json.loads(store.read_text(encoding="utf-8")))
        self.assertEqual(self.client.delete("/api/event/same_event").status_code, 200)
        self.assertNotIn("same_event", json.loads(store.read_text(encoding="utf-8")))
        self.diagnosis()
        self.client.post("/api/event/same_event/status", json={"status": "resolved"})
        self.assertEqual(self.client.delete("/api/events").status_code, 200)
        self.assertFalse(store.exists())

    def test_config_preserves_unrelated_values_and_explicit_empty_fields(self):
        self.write(".env", "# preserve me\nUNRELATED_SECRET=private\nDEEPSEEK_API_KEY=old\nDEEPSEEK_MODEL=existing\n")
        self.write("config.json", {"selected_model": "deepseek-chat", "other_secret": "private", "custom_api_key": "old"})
        public = self.client.get("/api/config")
        self.assertNotIn("UNRELATED_SECRET", public.get_json()["env"])
        self.assertNotIn("other_secret", public.get_json()["model"])
        self.assertEqual(public.headers["Cache-Control"], "no-store")
        response = self.client.post("/api/config", json={"deepseek_api_key": "", "custom_api_key": ""})
        self.assertEqual(response.status_code, 200)
        updated = self.client.get("/api/config").get_json()
        self.assertEqual(updated["env"]["DEEPSEEK_API_KEY"], "")
        self.assertEqual(updated["env"]["DEEPSEEK_MODEL"], "existing")
        self.assertEqual(updated["model"]["custom_api_key"], "")
        self.assertIn("# preserve me\nUNRELATED_SECRET=private\n", (self.root / ".env").read_text())
        self.assertEqual(json.loads((self.root / "config.json").read_text())["other_secret"], "private")

    def test_config_validates_before_writes_and_does_not_interpolate_secrets(self):
        configuration = self.write(".env", "DEEPSEEK_API_KEY=original\n")
        for payload in ({"selected_model": "invalid"}, {"deepseek_api_key": None}, {"unknown": "value"},
                        {"deepseek_api_key": "injected\nOTHER=evil"}, {"custom_endpoint": "file:///etc/passwd"},
                        {"custom_endpoint": "https://user:password@example.com"}):
            self.assertEqual(self.client.post("/api/config", json=payload).status_code, 400)
            self.assertEqual(configuration.read_text(), "DEEPSEEK_API_KEY=original\n")
        self.assertEqual(self.client.post("/api/config", json={"deepseek_api_key": "literal-${HOME}-'\\value"}).status_code, 200)
        self.assertEqual(self.client.get("/api/config").get_json()["env"]["DEEPSEEK_API_KEY"], "literal-${HOME}-'\\value")

    def test_config_symlink_rejected_before_other_config_is_written(self):
        environment = self.write(".env", "DEEPSEEK_API_KEY=keep\n")
        with tempfile.TemporaryDirectory() as outside:
            external = Path(outside) / "config.json"
            external.write_text('{"secret":"outside"}')
            (self.root / "config.json").symlink_to(external)
            self.assertEqual(self.client.post("/api/config", json={"deepseek_api_key": "new"}).status_code, 400)
            self.assertEqual(environment.read_text(), "DEEPSEEK_API_KEY=keep\n")
            self.assertEqual(external.read_text(), '{"secret":"outside"}')

    def test_explicit_model_config_never_uses_ambient_key_or_parent_dotenv(self):
        self.write(".env", "DEEPSEEK_API_KEY=sibling-only\n")
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "original-copy", "DEEPSEEK_BASE_URL": "https://wrong.example"}):
            configuration = load_deepseek_config(project_root=self.root)
            self.assertEqual(configuration.api_key, "sibling-only")
            self.assertEqual(configuration.base_url, "https://api.deepseek.com")
            self.write(".env", "DEEPSEEK_API_KEY=''\n")
            with self.assertRaises(RuntimeError):
                load_deepseek_config(project_root=self.root)

    def test_scan_uses_valid_completed_main_results_and_rejects_raw_symlinks(self):
        self.write("data/raw/dbsLogs/same_event/log.txt", "raw")
        self.write("experiments/output/event-diagnosis/same_event/event_diagnosis.json", "broken")
        response = self.client.post("/api/scan-new-logs", json={})
        self.assertEqual(response.get_json()["new_events"], ["same_event"])
        with tempfile.TemporaryDirectory() as outside:
            (self.root / "data/raw/dbsLogs/escaped").symlink_to(outside, target_is_directory=True)
            self.assertEqual(self.client.post("/api/scan-new-logs", json={}).status_code, 400)

    def test_task_is_registered_before_start_and_busy_events_are_guarded(self):
        self.prepare_pipeline()
        tasks = self.application.extensions["oms_tasks"]

        def inspect_registration():
            self.assertEqual(len(tasks), 1)
            self.assertEqual(next(iter(tasks.values()))["status"], "queued")

        with patch("api_server.threading.Thread") as worker:
            worker.return_value.start.side_effect = inspect_registration
            response = self.client.post("/api/run-diagnosis", json={"event_ids": ["same_event"]})
        self.assertEqual(response.status_code, 200)
        task_id = response.get_json()["task_id"]
        self.assertEqual(self.client.get(f"/api/task/{task_id}").get_json()["status"], "queued")
        self.assertEqual(self.client.post("/api/run-diagnosis", json={"event_ids": ["same_event"]}).status_code, 409)
        self.assertEqual(self.client.delete("/api/event/same_event").status_code, 409)
        self.assertEqual(self.client.delete("/api/events").status_code, 409)
        stopped = self.client.post(f"/api/task/{task_id}/stop")
        self.assertEqual(stopped.status_code, 200)
        self.assertEqual(stopped.get_json()["status"], "stopped")
        self.assertEqual(tasks[task_id]["status"], "stopped")
        self.assertEqual(self.client.post(f"/api/task/{task_id}/stop").status_code, 409)
        self.assertEqual(self.client.post("/api/task/missing/stop").status_code, 404)
        # The worker thread that eventually runs must not revive a stopped task.
        worker.call_args.kwargs["target"](*worker.call_args.kwargs["args"])
        self.assertEqual(tasks[task_id]["status"], "stopped")

    def test_stop_terminates_running_stage_and_keeps_completed_stages(self):
        self.prepare_pipeline()
        with patch("api_server.threading.Thread") as worker:
            task_id = self.client.post("/api/run-diagnosis", json={"event_ids": ["same_event"]}).get_json()["task_id"]
        stage_calls = []

        def stage(*_arguments, **_options):
            process = Mock(pid=4321)
            process.poll.return_value = None
            stage_calls.append(process)
            if len(stage_calls) == 2:
                # The stop request arrives while the second stage is still running.
                process.wait.side_effect = lambda timeout: (self.client.post(f"/api/task/{task_id}/stop"), -15)[1]
            else:
                process.wait.return_value = 0
            return process

        with patch("api_server.sys.prefix", str(self.root / ".venv")), \
                patch("api_server.subprocess.Popen", side_effect=stage), \
                patch("api_server.os.killpg") as kill_group:
            worker.call_args.kwargs["target"](*worker.call_args.kwargs["args"])
        self.assertEqual(len(stage_calls), 2)
        kill_group.assert_called_once()
        self.assertEqual(kill_group.call_args.args[0], 4321)
        task = self.client.get(f"/api/task/{task_id}").get_json()
        self.assertEqual(task["status"], "stopped")
        self.assertIn("after 1 of 6 stages", task["message"])
        # The stopped task no longer blocks deleting this event's partial outputs.
        self.assertNotEqual(self.client.delete("/api/event/same_event").status_code, 409)

    def test_task_history_survives_restart_and_interrupts_active_tasks(self):
        self.prepare_pipeline()
        with patch("api_server.threading.Thread"):
            active_id = self.client.post("/api/run-diagnosis", json={"event_ids": ["same_event"]}).get_json()["task_id"]
        tasks = self.application.extensions["oms_tasks"]
        tasks["finished-task"] = {"status": "completed", "progress": 100, "message": "Diagnosis completed",
                                  "started_at": "2026-10-01T00:00:00", "event_ids": ["older_event"]}
        self.client.post(f"/api/task/{active_id}/stop")

        restarted = create_app(self.root).test_client()
        history = restarted.get("/api/tasks").get_json()
        self.assertEqual(history["finished-task"]["status"], "completed")
        self.assertEqual(history[active_id]["status"], "stopped")

        with patch("api_server.threading.Thread"):
            running_id = restarted.post("/api/run-diagnosis", json={"event_ids": ["same_event"]}).get_json()["task_id"]
        interrupted = create_app(self.root).test_client().get(f"/api/task/{running_id}").get_json()
        self.assertEqual(interrupted["status"], "failed")
        self.assertIn("restart", interrupted["message"])

    def test_corrupt_task_history_is_ignored(self):
        self.write("experiments/output/web-tasks.json", "{not json")
        self.assertEqual(create_app(self.root).test_client().get("/api/tasks").get_json(), {})

    def test_diagnosis_rejects_nested_raw_symlinks_before_registering_worker(self):
        self.prepare_pipeline()
        with tempfile.TemporaryDirectory() as outside:
            (self.root / "data/raw/dbsLogs/same_event/escape").symlink_to(outside, target_is_directory=True)
            with patch("api_server.threading.Thread") as worker:
                response = self.client.post("/api/run-diagnosis", json={"event_ids": ["same_event"]})
            self.assertEqual(response.status_code, 400)
            worker.assert_not_called()
            self.assertEqual(self.application.extensions["oms_tasks"], {})

    def test_scheduling_advice_uses_selected_copy_settings_without_live_call(self):
        self.diagnosis()
        self.write(".env", "DEEPSEEK_API_KEY=sibling-key\n")
        completion = Mock()
        completion.choices = [Mock(message=Mock(content='{"scheduling_decision":"forbid"}'))]
        completion.usage = Mock(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        with patch("openai.OpenAI") as client_factory:
            client_factory.return_value.__enter__.return_value.chat.completions.create.return_value = completion
            response = self.client.post("/api/scheduling-advice", json={"event_id": "same_event"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["advice"]["scheduling_decision"], "forbid")
        self.assertEqual(response.get_json()["usage"]["total_tokens"], 15)
        self.assertEqual(client_factory.call_args.kwargs["api_key"], "sibling-key")
        self.assertEqual(client_factory.call_args.kwargs["base_url"], "https://api.deepseek.com")
        self.assertEqual(client_factory.call_args.kwargs["timeout"], 90)
        self.assertEqual(client_factory.call_args.kwargs["max_retries"], 0)
        client_factory.return_value.__exit__.assert_called_once()

    def test_scheduling_advice_classifies_model_failures_without_exposing_secrets(self):
        self.diagnosis()
        self.write(".env", "DEEPSEEK_API_KEY=private-test-key\n")
        upstream_request = Request("POST", "https://model.example/chat/completions")
        failure_cases = [
            (APITimeoutError(request=upstream_request), 504, "超时"),
            (APIConnectionError(request=upstream_request), 502, "无法连接"),
            (AuthenticationError("private-test-key", response=Response(401, request=upstream_request), body=None),
             502, "鉴权失败"),
            (RateLimitError("private-test-key", response=Response(429, request=upstream_request), body=None),
             503, "限流或配额不足"),
            (APIStatusError("private-test-key", response=Response(500, request=upstream_request), body=None),
             502, "HTTP 500"),
            (RuntimeError("private-test-key"), 502, "生成失败"),
        ]
        for failure, expected_status, expected_message in failure_cases:
            with self.subTest(failure=type(failure).__name__), \
                    patch("openai.OpenAI") as client_factory, \
                    self.assertLogs(self.application.logger, level="WARNING") as captured_logs:
                client = client_factory.return_value.__enter__.return_value
                client.chat.completions.create.side_effect = failure
                response = self.client.post("/api/scheduling-advice", json={"event_id": "same_event"})
            self.assertEqual(response.status_code, expected_status)
            self.assertEqual(response.get_json()["status"], "error")
            self.assertIn(expected_message, response.get_json()["message"])
            self.assertNotIn("private-test-key", response.get_data(as_text=True))
            self.assertIn(type(failure).__name__, " ".join(captured_logs.output))
            self.assertNotIn("private-test-key", " ".join(captured_logs.output))
            client_factory.return_value.__exit__.assert_called_once()

    def test_worker_uses_same_pipeline_and_sanitized_sibling_environment(self):
        self.prepare_pipeline()
        self.write(".env", "DEEPSEEK_API_KEY=copy-key\n")
        with patch("api_server.threading.Thread") as worker:
            response = self.client.post("/api/run-diagnosis", json={"event_ids": ["same_event"]})
        worker_arguments = worker.call_args.kwargs
        with patch("api_server.sys.prefix", str(self.root / ".venv")), \
                patch("api_server.subprocess.Popen") as execute, \
                patch.dict(os.environ, {"VIRTUAL_ENV": "/old/.venv", "PYTHONPATH": "/old", "DEEPSEEK_API_KEY": "old-key"}):
            execute.return_value.wait.return_value = 0
            worker_arguments["target"](*worker_arguments["args"])
        self.assertEqual(execute.call_count, 6)
        for call in execute.call_args_list:
            self.assertNotEqual(call.args[0][0], "uv")
            self.assertEqual(call.kwargs["cwd"], self.root)
            self.assertTrue(call.kwargs["start_new_session"])
            self.assertNotIn("VIRTUAL_ENV", call.kwargs["env"])
            self.assertNotIn("PYTHONPATH", call.kwargs["env"])
            self.assertEqual(call.kwargs["env"]["DEEPSEEK_API_KEY"], "copy-key")
        task_id = response.get_json()["task_id"]
        self.assertEqual(self.client.get(f"/api/task/{task_id}").get_json()["status"], "completed")

    def test_invalid_bodies_missing_advice_and_no_broad_cors(self):
        for url in ("/api/config", "/api/run-diagnosis", "/api/scan-new-logs", "/api/scheduling-advice"):
            self.assertEqual(self.client.post(url, json=[]).status_code, 400)
        self.assertEqual(self.client.post("/api/scheduling-advice", json={"event_id": "missing"}).status_code, 404)
        self.assertEqual(self.client.get("/api/task/missing").status_code, 404)
        self.assertNotIn("Access-Control-Allow-Origin", self.client.get("/api/health", headers={"Origin": "https://elsewhere.test"}).headers)


if __name__ == "__main__":
    unittest.main()
