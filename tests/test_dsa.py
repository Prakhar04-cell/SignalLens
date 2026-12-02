"""Phase 2 unit tests: explicit DSA structures (HashCache, Queue, Graph, MaxHeap)."""

from __future__ import annotations

from app.dsa import (
    AnalysisQueue,
    SHA256HashCache,
    SignalGraph,
    SignalMaxHeap,
    StageTask,
    compute_sha256,
)


def test_sha256_hash_cache_dedup_collisions_and_lru_eviction() -> None:
    k1 = compute_sha256(b"image-bytes-1", "Claim A")
    k1_ws = compute_sha256(b"image-bytes-1", "  claim   a ")
    k2 = compute_sha256(b"image-bytes-2", "Claim B")
    k3 = compute_sha256(b"image-bytes-3", "Claim C")
    assert k1 == k1_ws
    assert k1 != k2

    # Force small capacity & small bucket count to exercise chaining + LRU eviction
    cache = SHA256HashCache(capacity=2, initial_buckets=2)
    cache.put(k1, {"verdict": "Authentic"})
    cache.put(k2, {"verdict": "Synthetic"})
    assert len(cache) == 2

    # Access k1 so k2 becomes LRU
    hit = cache.get(k1)
    assert hit == {"verdict": "Authentic"}

    # Inserting k3 should evict k2
    cache.put(k3, {"verdict": "Manipulated"})
    assert cache.contains(k1)
    assert not cache.contains(k2)
    assert cache.contains(k3)

    stats = cache.stats()
    assert stats["hits"] == 1
    assert stats["evictions"] == 1
    assert cache.get("nonexistent-key") is None
    assert cache.stats()["misses"] == 1


def test_analysis_queue_fifo_order_and_execution() -> None:
    executed_order: list[str] = []

    def make_handler(name: str, sig_count: int):
        def _handler(ctx: dict) -> dict:
            executed_order.append(name)
            ctx["trace"].append(name)
            return {
                "status": "completed",
                "signals": [{"signal_key": f"{name}.s{i}"} for i in range(sig_count)],
                "detail": f"{name} ok",
            }
        return _handler

    q = AnalysisQueue()
    q.enqueue_many(
        [
            StageTask(stage="metadata", handler=make_handler("metadata", 2)),
            StageTask(stage="vision", handler=make_handler("vision", 3)),
            StageTask(stage="text", handler=make_handler("text", 1)),
        ]
    )
    assert q.stage_names() == ["metadata", "vision", "text"]

    signals, trace = q.drain_and_execute({"trace": []})
    assert executed_order == ["metadata", "vision", "text"]
    assert q.is_empty()
    assert len(signals) == 6
    assert [t["stage"] for t in trace] == ["metadata", "vision", "text"]
    assert [t["queue_position"] for t in trace] == [1, 2, 3]


def test_signal_graph_conflict_detection_and_bfs() -> None:
    signals = [
        {
            "signal_key": "meta.exif_camera_present",
            "modality": "metadata",
            "polarity": "authentic",
            "score": 0.9,
            "weight": 0.8,
            "contribution": 0.72,
            "label": "EXIF present",
        },
        {
            "signal_key": "vision.fft_grid_anomaly",
            "modality": "vision",
            "polarity": "synthetic",
            "score": 0.85,
            "weight": 0.9,
            "contribution": 0.765,
            "label": "FFT anomaly",
        },
        {
            "signal_key": "text.synthetic_registry_match",
            "modality": "text",
            "polarity": "synthetic",
            "score": 0.8,
            "weight": 0.95,
            "contribution": 0.76,
            "label": "Synthetic match",
        },
    ]

    graph = SignalGraph.build_from_signals(signals)
    summary = graph.summary()

    # metadata(authentic) conflicts with both vision(synthetic) and text(synthetic)
    assert summary["node_count"] == 3
    assert summary["conflict_count"] == 2
    # vision(synthetic) supports text(synthetic)
    assert summary["support_count"] == 1
    assert summary["conflict_ratio"] > 0.5

    # BFS along support edges should connect vision & text while leaving metadata isolated
    support_cluster = graph.bfs_reachable("vision.fft_grid_anomaly", relation_filter="supports")
    assert set(support_cluster) == {"vision.fft_grid_anomaly", "text.synthetic_registry_match"}


def test_signal_max_heap_ranking_and_non_destructive_top_k() -> None:
    signals = [
        {"signal_key": "s1", "score": 0.4, "weight": 0.5, "contribution": 0.20},
        {"signal_key": "s2", "score": 0.9, "weight": 0.9, "contribution": 0.81},
        {"signal_key": "s3", "score": 0.7, "weight": 0.8, "contribution": 0.56},
        {"signal_key": "s4", "score": 0.9, "weight": 0.9, "contribution": 0.81},
    ]
    heap = SignalMaxHeap()
    heap.heapify_from(signals)

    top3 = heap.top_k(3)
    assert len(top3) == 3
    assert top3[0]["contribution"] == 0.81
    assert top3[1]["contribution"] == 0.81
    assert top3[2]["signal_key"] == "s3"
    assert [s["rank_order"] for s in top3] == [1, 2, 3]

    # Original heap size must remain untouched after top_k()
    assert len(heap) == 4
    popped = heap.pop_max()
    assert popped is not None
    assert popped["contribution"] == 0.81
    assert len(heap) == 3
