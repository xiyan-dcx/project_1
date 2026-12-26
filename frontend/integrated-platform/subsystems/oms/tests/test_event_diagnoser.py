from __future__ import annotations

import unittest

from diagnosis.event_diagnoser import build_rule_candidates, finalize_event_output_payload


class EventDiagnoserTests(unittest.TestCase):
    def test_build_rule_candidates_counts_ip_mentions_in_chinese_sentences(self) -> None:
        host_analyses = [
            {
                "host_ip": "10.0.3.12",
                "device_analysis": {
                    "cross_service_findings": [
                        {
                            "finding": "多个服务报告与IP 10.0.3.13的网络连接问题，包括超时和连接重置。",
                            "evidence_refs": ["10.0.3.12/pengyun-console/console.log.jsonl#300"],
                        }
                    ],
                    "service_assessments": [],
                },
            },
            {
                "host_ip": "10.0.3.13",
                "device_analysis": {
                    "cross_service_findings": [],
                    "service_assessments": [],
                },
            },
            {
                "host_ip": "10.0.3.14",
                "device_analysis": {
                    "cross_service_findings": [
                        {
                            "finding": "网络连接异常，涉及与IP 10.0.3.13的通信失败，影响协调功能。",
                            "evidence_refs": ["10.0.3.14/pengyun-datanode/datanode.log.jsonl#14"],
                        }
                    ],
                    "service_assessments": [],
                },
            },
        ]
        host_temporal_features = {
            "10.0.3.12": {
                "host_ip": "10.0.3.12",
                "last_seen_gap_seconds_to_global_latest": 13,
                "abrupt_stop_suspected": False,
                "failure_fanout_inbound_host_count": 0,
            },
            "10.0.3.13": {
                "host_ip": "10.0.3.13",
                "last_seen_gap_seconds_to_global_latest": 9,
                "abrupt_stop_suspected": False,
                "failure_fanout_inbound_host_count": 2,
            },
            "10.0.3.14": {
                "host_ip": "10.0.3.14",
                "last_seen_gap_seconds_to_global_latest": 0,
                "abrupt_stop_suspected": False,
                "failure_fanout_inbound_host_count": 0,
            },
        }

        candidates = build_rule_candidates(
            host_analyses=host_analyses,
            host_temporal_features=host_temporal_features,
        )

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["target_host"], "10.0.3.13")
        self.assertEqual(candidates[0]["hypothesis"], "host_shutdown_or_poweroff")

    def test_finalize_event_output_backfills_primary_host_from_unique_rule_candidate(self) -> None:
        payload = {
            "event_diagnosis": {
                "overall_severity": "high",
                "executive_summary": "跨主机连接异常集中指向 10.0.3.13。",
                "primary_failed_host": None,
                "suspected_root_causes": [],
                "fault_propagation": [],
                "final_diagnosis": {
                    "statement": "事件根因为主机10.0.3.13不可达。",
                    "root_cause_category": "host_network_partition_or_isolation",
                    "differential_rationale": "",
                    "confidence": "high",
                    "adopted_rule_candidates": [],
                },
            }
        }
        host_temporal_features = {
            "10.0.3.12": {"host_ip": "10.0.3.12"},
            "10.0.3.13": {"host_ip": "10.0.3.13"},
            "10.0.3.14": {"host_ip": "10.0.3.14"},
        }
        rule_candidates = [
            {
                "hypothesis": "host_shutdown_or_poweroff",
                "target_host": "10.0.3.13",
                "score": 0.89,
            }
        ]

        finalized = finalize_event_output_payload(
            payload,
            host_temporal_features=host_temporal_features,
            rule_candidates=rule_candidates,
            host_analyses=[],
        )

        event_diag = finalized["event_diagnosis"]
        final_diag = event_diag["final_diagnosis"]
        self.assertEqual(event_diag["primary_failed_host"], "10.0.3.13")
        self.assertEqual(final_diag["root_cause_category"], "host_shutdown_or_poweroff")
        self.assertIn("关机/掉电", final_diag["statement"])

    def test_build_rule_candidates_prefers_shutdown_when_local_death_signal_exists(self) -> None:
        host_analyses = [
            {
                "host_ip": "10.0.3.12",
                "device_analysis": {
                    "device_summary": "",
                    "cross_service_findings": [
                        {
                            "finding": "多个服务在与10.0.3.13的通信中出现超时和连接重置。",
                            "impacted_services": [
                                "pengyun-console",
                                "pengyun-datanode",
                                "pengyun-system_daemon",
                            ],
                            "evidence_refs": ["10.0.3.12/pengyun-console/console.log.jsonl#300"],
                        }
                    ],
                    "service_assessments": [],
                },
            },
            {
                "host_ip": "10.0.3.13",
                "device_analysis": {
                    "device_summary": "主机10.0.3.13本机服务状态异常，DataNode服务已死亡但状态仍为ACTIVE。",
                    "cross_service_findings": [
                        {
                            "finding": "跨主机通信失败：pengyun-datanode广播请求仅成功发送到1个端点，对端主机10.0.3.12和10.0.3.14返回异常。",
                            "impacted_services": ["pengyun-datanode", "pengyun-console"],
                            "evidence_refs": ["10.0.3.13/pengyun-datanode/datanode.log.jsonl#3898"],
                        }
                    ],
                    "service_assessments": [
                        {
                            "service": "pengyun-deployment_daemon",
                            "summary": "报告DataNode服务已死亡但状态为ACTIVE，Console服务PID获取结果为0。",
                        },
                        {
                            "service": "pengyun-datanode",
                            "summary": "与对端主机10.0.3.12和10.0.3.14通信失败。",
                        },
                    ],
                },
            },
            {
                "host_ip": "10.0.3.14",
                "device_analysis": {
                    "device_summary": "",
                    "cross_service_findings": [
                        {
                            "finding": "多个服务在与10.0.3.13的通信中出现超时和连接拒绝。",
                            "impacted_services": [
                                "pengyun-drivercontainer",
                                "pengyun-instancehub",
                            ],
                            "evidence_refs": ["10.0.3.14/pengyun-drivercontainer/drivercontainer.log.jsonl#84"],
                        }
                    ],
                    "service_assessments": [],
                },
            },
        ]
        host_temporal_features = {
            "10.0.3.12": {
                "host_ip": "10.0.3.12",
                "last_seen_gap_seconds_to_global_latest": 13,
                "abrupt_stop_suspected": False,
                "failure_fanout_inbound_host_count": 2,
            },
            "10.0.3.13": {
                "host_ip": "10.0.3.13",
                "last_seen_gap_seconds_to_global_latest": 9,
                "abrupt_stop_suspected": False,
                "failure_fanout_inbound_host_count": 2,
            },
            "10.0.3.14": {
                "host_ip": "10.0.3.14",
                "last_seen_gap_seconds_to_global_latest": 0,
                "abrupt_stop_suspected": False,
                "failure_fanout_inbound_host_count": 2,
            },
        }

        candidates = build_rule_candidates(host_analyses, host_temporal_features)

        self.assertTrue(candidates)
        self.assertEqual(candidates[0]["target_host"], "10.0.3.13")
        self.assertEqual(candidates[0]["hypothesis"], "host_shutdown_or_poweroff")
        self.assertGreaterEqual(
            candidates[0]["support_features"]["local_shutdown_signal_count"], 1
        )


if __name__ == "__main__":
    unittest.main()
