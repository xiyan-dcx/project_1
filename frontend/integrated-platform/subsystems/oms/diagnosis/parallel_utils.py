from __future__ import annotations


def normalize_worker_count(requested: int | None, item_count: int) -> int:
    """Clamp worker count to a safe range for the current workload."""
    if item_count <= 0:
        return 1

    try:
        workers = int(requested or 1)
    except (TypeError, ValueError):
        workers = 1

    if workers < 1:
        workers = 1
    return min(workers, item_count)
