from __future__ import annotations

import unittest

from scripts.run_event_diagnosis import render_event_diagnosis_markdown


class EventMarkdownTests(unittest.TestCase):
    def test_render_event_markdown_includes_mermaid_and_evidence(self) -> None:
        result_payload = {
            "generated_at": "2026-04-21T12:00:00",
            "host_count": 3,
            "input_context": {
                "topology": {
                    "hosts": ["10.0.3.12", "10.0.3.13", "10.0.3.14"],
                    "edges": [
                        ["10.0.3.12", "10.0.3.13"],
                        ["10.0.3.13", "10.0.3.14"],
                    ],
                },
                "labels": {
                    "secondary_faults": [],
                },
            },
            "host_analyses": [
                {
                    "host_ip": "10.0.3.12",
                    "device_analysis": {
                        "overall_risk": "medium",
                        "device_summary": "10.0.3.12 reports dependency timeout to 10.0.3.13.",
                        "cross_service_findings": [
                            {
                                "finding": "console timeout to 10.0.3.13",
                                "severity": "high",
                                "evidence_refs": [
                                    "10.0.3.12/pengyun-console/console.log.jsonl#300"
                                ],
                            }
                        ],
                    },
                }
            ],
            "rule_candidates": [
                {
                    "hypothesis": "host_shutdown_or_poweroff",
                    "target_host": "10.0.3.13",
                    "score": 0.89,
                    "rationale": "Inbound failures concentrate on 10.0.3.13.",
                    "evidence_refs": [
                        "10.0.3.12/pengyun-console/console.log.jsonl#300"
                    ],
                }
            ],
            "background_noise_candidates": [],
            "llm": {
                "llm_output": {
                    "event_diagnosis": {
                        "overall_severity": "high",
                        "primary_failed_host": "10.0.3.13",
                        "executive_summary": "10.0.3.13 is the most likely primary failed host.",
                        "fault_propagation": [
                            {
                                "stage": "Primary host failure",
                                "description": "10.0.3.13 becomes unavailable first.",
                                "evidence_refs": [
                                    "10.0.3.12/pengyun-console/console.log.jsonl#300"
                                ],
                            }
                        ],
                        "suspected_root_causes": [
                            {
                                "cause": "10.0.3.13 shut down unexpectedly.",
                                "confidence": "high",
                                "impacted_hosts": ["10.0.3.12", "10.0.3.14"],
                                "impacted_services": ["pengyun-console"],
                                "evidence_refs": [
                                    "10.0.3.12/pengyun-console/console.log.jsonl#300"
                                ],
                            }
                        ],
                        "final_diagnosis": {
                            "statement": "Primary fault is host 10.0.3.13 shutdown.",
                            "root_cause_category": "host_shutdown_or_poweroff",
                            "confidence": "high",
                            "differential_rationale": "Network partition is less consistent with the evidence.",
                            "adopted_rule_candidates": [
                                "host_shutdown_or_poweroff (target_host: 10.0.3.13)"
                            ],
                        },
                    }
                }
            },
        }

        markdown = render_event_diagnosis_markdown(
            group_name="sample_event",
            result_payload=result_payload,
            model="deepseek-chat",
        )

        self.assertIn("## Topology And Propagation", markdown)
        self.assertIn("```mermaid", markdown)
        self.assertIn("classDef primaryHost", markdown)
        self.assertIn("linkStyle 0", markdown)
        self.assertNotIn("%%{init:", markdown)
        self.assertNotIn("color:#9a3412", markdown)
        self.assertIn("## Fault Propagation", markdown)
        self.assertIn("`10.0.3.12/pengyun-console/console.log.jsonl#300`", markdown)
        self.assertNotIn("## Host Snapshots", markdown)
        self.assertIn("shutdown", markdown)
        self.assertIn("Primary host is highlighted in red", markdown)

    def test_render_event_markdown_mentions_missing_topology_manifest(self) -> None:
        result_payload = {
            "generated_at": "2026-04-21T12:00:00",
            "host_count": 2,
            "input_context": {},
            "rule_candidates": [],
            "background_noise_candidates": [],
            "llm": {
                "llm_output": {
                    "event_diagnosis": {
                        "overall_severity": "high",
                        "primary_failed_host": "10.0.3.13",
                        "executive_summary": "summary",
                        "fault_propagation": [],
                        "suspected_root_causes": [
                            {
                                "cause": "service process failure on 10.0.3.13",
                                "confidence": "high",
                                "impacted_hosts": ["10.0.3.12"],
                                "impacted_services": ["pengyun-console"],
                                "evidence_refs": [],
                            }
                        ],
                        "final_diagnosis": {
                            "statement": "statement",
                            "root_cause_category": "service_process_failure",
                            "confidence": "high",
                            "differential_rationale": "",
                            "adopted_rule_candidates": [],
                        },
                    }
                }
            },
        }
        markdown = render_event_diagnosis_markdown(
            group_name="sample_event_no_topology",
            result_payload=result_payload,
            model="deepseek-chat",
        )
        self.assertIn("No topology manifest was available", markdown)
        self.assertIn("service failure", markdown)
        self.assertIn("classDef impactedHost", markdown)


if __name__ == "__main__":
    unittest.main()
