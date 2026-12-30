"""Lightweight latency measurement utilities (cold vs warm timing)."""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from contextlib import contextmanager
from typing import Iterator

logger = logging.getLogger("jarvis.metrics")


class LatencyTracker:
    """Tracks real timing measurements for voice, routing, LLM, screen, and actions."""

    def __init__(self, max_samples: int = 200) -> None:
        self._max_samples = max_samples
        self._samples: dict[str, list[float]] = defaultdict(list)

    def record(self, stage: str, elapsed_ms: float) -> None:
        bucket = self._samples[stage]
        bucket.append(elapsed_ms)
        if len(bucket) > self._max_samples:
            del bucket[0]
        logger.debug("Latency [%s]: %.2f ms", stage, elapsed_ms)

    @contextmanager
    def measure(self, stage: str) -> Iterator[None]:
        start = time.perf_counter()
        try:
            yield
        finally:
            self.record(stage, (time.perf_counter() - start) * 1000.0)

    def last_ms(self, stage: str) -> float | None:
        bucket = self._samples.get(stage)
        return bucket[-1] if bucket else None

    def summary(self) -> dict[str, dict[str, float]]:
        result: dict[str, dict[str, float]] = {}
        for stage, values in self._samples.items():
            if not values:
                continue
            ordered = sorted(values)
            count = len(ordered)
            result[stage] = {
                "count": float(count),
                "avg_ms": round(sum(ordered) / count, 2),
                "min_ms": round(ordered[0], 2),
                "max_ms": round(ordered[-1], 2),
                "last_ms": round(ordered[-1], 2),
            }
        return result
