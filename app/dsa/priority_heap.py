"""DSA Component 4: Max-Heap / Priority Queue (`heapq`) for Signal Ranking.

Python's `heapq` implements a binary min-heap. `SignalMaxHeap` stores negated
priority keys `(-contribution, -score, sequence_id, signal)` to provide true
Max-Heap semantics for ranking top contributing forensic signals.

Complexity:
  - `push`: O(log N)
  - `pop_max`: O(log N)
  - `top_k`: O(N + K log N) via heapify/extraction
"""

from __future__ import annotations

import copy
import heapq
from typing import Any


class SignalMaxHeap:
    """Binary Max-Heap over forensic signals ordered by contribution magnitude."""

    def __init__(self) -> None:
        self._heap: list[tuple[float, float, int, dict[str, Any]]] = []
        self._seq = 0

    def push(self, signal: dict[str, Any]) -> None:
        """Insert a signal dictionary into the Max-Heap in O(log N)."""
        contribution = float(signal.get("contribution", 0.0))
        score = float(signal.get("score", 0.0))
        self._seq += 1
        entry = (-contribution, -score, self._seq, copy.deepcopy(signal))
        heapq.heappush(self._heap, entry)

    def heapify_from(self, signals: list[dict[str, Any]]) -> None:
        """Build the Max-Heap in O(N) time from an iterable of signals."""
        self._heap = []
        for sig in signals:
            self._seq += 1
            contribution = float(sig.get("contribution", 0.0))
            score = float(sig.get("score", 0.0))
            self._heap.append((-contribution, -score, self._seq, copy.deepcopy(sig)))
        heapq.heapify(self._heap)

    def peek_max(self) -> dict[str, Any] | None:
        """Return the highest-contribution signal without removing it in O(1)."""
        if not self._heap:
            return None
        return copy.deepcopy(self._heap[0][3])

    def pop_max(self) -> dict[str, Any] | None:
        """Remove and return the highest-contribution signal in O(log N)."""
        if not self._heap:
            return None
        _, _, _, sig = heapq.heappop(self._heap)
        return sig

    def top_k(self, k: int = 5) -> list[dict[str, Any]]:
        """Non-destructively extract the top K signals ordered by contribution."""
        if k <= 0 or not self._heap:
            return []
        scratch = list(self._heap)
        heapq.heapify(scratch)
        ranked: list[dict[str, Any]] = []
        count = min(k, len(scratch))
        for rank in range(1, count + 1):
            _, _, _, sig = heapq.heappop(scratch)
            item = copy.deepcopy(sig)
            item["rank_order"] = rank
            ranked.append(item)
        return ranked

    def is_empty(self) -> bool:
        """Return True if the heap has no signals."""
        return len(self._heap) == 0

    def __len__(self) -> int:
        return len(self._heap)
