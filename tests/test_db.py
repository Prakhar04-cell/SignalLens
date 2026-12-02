"""Phase 1 tests: SQLite schema initialization, seeding, and persistence."""

from __future__ import annotations

from pathlib import Path

from app.db import (
    fetch_history,
    fetch_reference_claims,
    fetch_submission_detail,
    find_submission_by_hash,
    get_db_stats,
    init_db,
    save_submission,
    seed_database,
)


def test_init_and_idempotent_seeding(tmp_path: Path) -> None:
    db_path = tmp_path / "test_signallens.db"
    init_db(db_path)

    first = seed_database(db_path, include_sample_submissions=True)
    assert first["inserted_claims"] >= 10
    assert first["inserted_submissions"] == 4

    # Running seed_database again must not duplicate rows
    second = seed_database(db_path, include_sample_submissions=True)
    assert second["inserted_claims"] == 0
    assert second["inserted_submissions"] == 0

    claims = fetch_reference_claims(db_path)
    assert len(claims) == first["inserted_claims"]

    history = fetch_history(limit=10, db_path=db_path)
    assert len(history) == 4
    verdicts = {item["verdict"] for item in history}
    assert verdicts == {"Authentic", "Manipulated", "Synthetic", "Unverifiable"}


def test_save_lookup_and_stats(tmp_path: Path) -> None:
    db_path = tmp_path / "test_roundtrip.db"
    seed_database(db_path, include_sample_submissions=False)

    sub = {
        "submission_uid": "unit-test-001",
        "sha256_hash": "a" * 64,
        "filename": "probe.png",
        "media_type": "image",
        "claim_text": "Test claim",
        "verdict": "Authentic",
        "confidence": 0.92,
        "uncertainty": 0.08,
        "cache_hit": False,
        "processing_ms": 5.5,
        "stage_trace": [{"stage": "metadata", "status": "completed", "duration_ms": 1.0}],
        "graph_summary": {"node_count": 1, "edge_count": 0, "conflict_count": 0},
        "summary": "Clean unit test submission",
    }
    signals = [
        {
            "signal_key": "meta.exif_camera_present",
            "modality": "metadata",
            "label": "EXIF present",
            "polarity": "authentic",
            "score": 0.9,
            "weight": 0.8,
            "contribution": 0.72,
            "detail": "Synthetic test EXIF",
            "rank_order": 1,
        }
    ]
    save_submission(sub, signals, db_path=db_path)

    found = find_submission_by_hash("a" * 64, db_path=db_path)
    assert found is not None
    assert found["submission_uid"] == "unit-test-001"
    assert len(found["top_signals"]) == 1
    assert found["top_signals"][0]["signal_key"] == "meta.exif_camera_present"

    detail = fetch_submission_detail("unit-test-001", db_path=db_path)
    assert detail is not None
    assert detail["verdict"] == "Authentic"

    stats = get_db_stats(db_path=db_path)
    assert stats["submissions"] == 1
    assert stats["signals"] == 1
    assert stats["reference_claims"] >= 10
