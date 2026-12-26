from __future__ import annotations

import unittest

from diagnosis.fault_taxonomy import extract_ipv4_addresses, normalize_fault_category


class FaultTaxonomyTests(unittest.TestCase):
    def test_extract_ipv4_addresses_handles_chinese_boundaries(self) -> None:
        text = "多个服务报告与IP 10.0.3.13的网络连接问题，并且对10.0.3.14上服务的访问也超时。"
        self.assertEqual(
            extract_ipv4_addresses(text),
            ["10.0.3.13", "10.0.3.14"],
        )

    def test_normalize_fault_category_prefers_specific_config_signals(self) -> None:
        category = normalize_fault_category(
            "host_network_or_service_unreachable",
            statement="事件根因为主机10.0.3.13的配置管理缺陷，cluster.yaml 缺失且 license 文件无法加载。",
        )
        self.assertEqual(category, "config_or_env_misconfig")

    def test_normalize_fault_category_detects_shutdown_from_text(self) -> None:
        category = normalize_fault_category(
            "",
            statement="system shutdown sequence started on host 10.0.3.13; sending stop signal to cluster services",
        )
        self.assertEqual(category, "host_shutdown_or_poweroff")


if __name__ == "__main__":
    unittest.main()
