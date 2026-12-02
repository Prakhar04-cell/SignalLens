"""DSA Component 2: FIFO Queue (collections.deque) for Staged Multimodal Analysis.

Enforces deterministic stage execution order:
    metadata -> vision -> text

Complexity:
  - Enqueue (`append`): O(1)
  - Dequeue (`popleft`): O(1)
  - Full stage drain: O(S) where S is the number of enqueued stages
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable


StageHandler = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass
class StageTask:
    """Single analysis stage task pushed onto the FIFO deque."""

    stage: str
    handler: StageHandler
    description: str = ""
    order_index: int = 0


@dataclass
class StageResult:
    """Execution telemetry produced when a stage task is dequeued and run."""

    stage: str
    status: str  # "completed" | "skipped" | "error"
    duration_ms: float
    signal_count: int
    queue_position: int
    detail: str = ""
    signals: list[dict[str, Any]] = field(default_factory=list)


class AnalysisQueue:
    """FIFO pipeline backed by `collections.deque` for staged multimodal analysis."""

    CANONICAL_ORDER = ("metadata", "vision", "text")

    def __init__(self) -> None:
        self._queue: deque[StageTask] = deque()
        self._processed_count = 0

    def enqueue(self, task: StageTask) -> None:
        """Append a stage task to the tail of the deque in O(1)."""
        task.order_index = len(self._queue) + 1
        self._queue.append(task)

    def enqueue_many(self, tasks: list[StageTask]) -> None:
        """Enqueue a sequence of tasks preserving FIFO order."""
        for task in tasks:
            self.enqueue(task)

    def dequeue(self) -> StageTask | None:
        """Pop and return the next stage task from the head of the deque in O(1)."""
        if not self._queue:
            return None
        return self._queue.popleft()

    def peek(self) -> StageTask | None:
        """Inspect the head task without removing it."""
        return self._queue[0] if self._queue else None

    def is_empty(self) -> bool:
        """Return True if no stage tasks remain in the queue."""
        return len(self._queue) == 0

    def stage_names(self) -> list[str]:
        """Return the ordered list of currently queued stage names."""
        return [task.stage for task in self._queue]

    def drain_and_execute(self, context: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Dequeue and run every stage in FIFO order, accumulating signals and traces.

        Each stage handler receives the shared mutable `context` dictionary and
        returns `{ "status": "completed"|"skipped", "signals": [...], "detail": str }`.
        """
        all_signals: list[dict[str, Any]] = []
        stage_trace: list[dict[str, Any]] = []
        position = 0

        while not self.is_empty():
            task = self.dequeue()
            if task is None:
                break
            position += 1
            start = time.perf_counter()
            try:
                outcome = task.handler(context)
                status = str(outcome.get("status", "completed"))
                stage_signals = list(outcome.get("signals", []))
                detail = str(outcome.get("detail", ""))
            except Exception as exc:  # Defensive fallback so a stage never crashes pipeline
                status = "error"
                stage_signals = []
                detail = f"Stage fallback triggered: {exc}"

            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 3)
            self._processed_count += 1
            all_signals.extend(stage_signals)
            stage_trace.append(
                {
                    "stage": task.stage,
                    "status": status,
                    "duration_ms": elapsed_ms,
                    "signal_count": len(stage_signals),
                    "queue_position": position,
                    "detail": detail,
                }
            )

        return all_signals, stage_trace

    def __len__(self) -> int:
        return len(self._queue)
