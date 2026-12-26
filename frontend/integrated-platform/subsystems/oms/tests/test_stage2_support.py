from __future__ import annotations

import unittest
from pathlib import Path

from diagnosis.stage2_support import (
    build_case_payload_from_llm_output,
    build_case_specs,
    build_experiment_configs,
    build_packet_plan,
)


class Stage2SupportTests(unittest.TestCase):
    def test_build_experiment_configs_splits_real_baseline_and_clean_mock(self) -> None:
        specs = build_case_specs()
        configs = build_experiment_configs(Path("/tmp/project"), specs)

        self.assertIn("e0_real_baseline.json", configs)
        self.assertIn("e1_clean_mock.json", configs)
        self.assertEqual(len(configs["e0_real_baseline.json"]["datasets"]), 2)
        self.assertEqual(len(configs["e1_clean_mock.json"]["datasets"]), 20)
        self.assertTrue(
            all(row["source"] == "real" for row in configs["e0_real_baseline.json"]["datasets"])
        )
        self.assertTrue(
            all(row["source"] == "mock" for row in configs["e1_clean_mock.json"]["datasets"])
        )

    def test_build_case_payload_from_llm_output_materializes_packet_payloads(self) -> None:
        spec = next(
            item for item in build_case_specs() if item["case_id"] == "clean_config_or_env_misconfig_01"
        )
        packet_plan = build_packet_plan(spec)
        llm_output = {
            "scenario_summary": "配置文件缺失导致主机 10.0.3.12 初始化失败，其余节点表现为下游配置校验错误。",
            "packet_drafts": [
                {
                    "path": item["path"],
                    "parse_bad_records": 0,
                    "evidence": [
                        {
                            "timestamp": "2026-02-02T09:31:00",
                            "level": "ERROR" if item["host_role"] == "primary" else "WARN",
                            "message": (
                                "cluster.yaml missing on primary host during bootstrap"
                                if item["host_role"] == "primary"
                                else "configuration digest from 10.0.3.12 mismatched during retry"
                            ),
                        }
                    ],
                }
                for item in packet_plan
            ],
        }

        payload = build_case_payload_from_llm_output(spec=spec, llm_output=llm_output)

        self.assertEqual(payload["manifest"]["case_id"], spec["case_id"])
        self.assertEqual(
            len(payload["manifest"]["packet_files"]),
            len(packet_plan),
        )
        self.assertEqual(len(payload["packets"]), len(packet_plan))
        first_packet = payload["packets"][0]["payload"]
        self.assertIn("feature_summary", first_packet)
        self.assertIn("rule_summary", first_packet)
        self.assertTrue(first_packet["evidence"])


if __name__ == "__main__":
    unittest.main()
