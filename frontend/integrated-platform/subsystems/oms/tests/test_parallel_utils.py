from __future__ import annotations

import unittest

from diagnosis.parallel_utils import normalize_worker_count
from scripts.run_experiment_suite import _resolve_worker_setting


class ParallelUtilsTests(unittest.TestCase):
    def test_normalize_worker_count_clamps_to_workload_size(self) -> None:
        self.assertEqual(normalize_worker_count(8, 3), 3)
        self.assertEqual(normalize_worker_count(0, 5), 1)
        self.assertEqual(normalize_worker_count(-2, 5), 1)

    def test_resolve_worker_setting_prefers_explicit_override(self) -> None:
        config = {"parallelism": {"digest_workers": 3}}
        self.assertEqual(
            _resolve_worker_setting(
                explicit_value=6,
                config=config,
                key="digest_workers",
            ),
            6,
        )

    def test_resolve_worker_setting_uses_config_and_sanitizes_invalid_values(self) -> None:
        self.assertEqual(
            _resolve_worker_setting(
                explicit_value=0,
                config={"parallelism": {"device_workers": "4"}},
                key="device_workers",
            ),
            4,
        )
        self.assertEqual(
            _resolve_worker_setting(
                explicit_value=0,
                config={"parallelism": {"device_workers": 0}},
                key="device_workers",
            ),
            1,
        )


if __name__ == "__main__":
    unittest.main()
