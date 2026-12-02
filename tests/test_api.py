"""Phase 4 integration tests: FastAPI endpoints & evaluation metrics."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from evaluate import evaluate_dataset
from tests.test_pipeline import _make_camera_jpeg_bytes, _make_synthetic_ai_png_bytes


def test_api_health_analyze_dedup_history_and_claims(tmp_path: Path) -> None:
    db_path = tmp_path / "api_test.db"
    app = create_app(db_path=db_path, seed_startup=True)

    with TestClient(app) as client:
        # 1. Health endpoint
        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        health_data = health_resp.json()
        assert health_data["status"] == "ok"
        assert health_data["db_stats"]["reference_claims"] >= 14
        assert health_data["db_stats"]["submissions"] == 4

        # 2. Empty payload rejected cleanly with 400
        bad_resp = client.post("/analyze", data={"claim_text": "   "})
        assert bad_resp.status_code == 400

        # 3. Analyze authentic upload + matching claim
        cam_bytes = _make_camera_jpeg_bytes(seed=11)
        claim = "NASA James Webb Space Telescope captured deep field infrared galaxies in SMACS 0723."
        resp1 = client.post(
            "/analyze",
            files={"file": ("jwst.jpg", cam_bytes, "image/jpeg")},
            data={"claim_text": claim},
        )
        assert resp1.status_code == 200
        body1 = resp1.json()
        assert body1["verdict"] == "Authentic"
        assert body1["cache_hit"] is False
        assert 0.0 <= body1["confidence"] <= 1.0
        assert 0.0 <= body1["uncertainty"] <= 1.0
        assert len(body1["top_signals"]) >= 1
        assert [s["stage"] for s in body1["stage_trace"]] == ["metadata", "vision", "text"]

        # 4. Duplicate request triggers SHA-256 HashCache hit
        resp2 = client.post(
            "/analyze",
            files={"file": ("jwst.jpg", cam_bytes, "image/jpeg")},
            data={"claim_text": claim},
        )
        assert resp2.status_code == 200
        body2 = resp2.json()
        assert body2["cache_hit"] is True
        assert body2["sha256_hash"] == body1["sha256_hash"]

        # 5. Synthetic image + conflicting raw claim triggers conflict graph
        ai_bytes = _make_synthetic_ai_png_bytes()
        resp3 = client.post(
            "/analyze",
            files={"file": ("render.png", ai_bytes, "image/png")},
            data={"claim_text": "Unedited raw camera original photo."},
        )
        assert resp3.status_code == 200
        body3 = resp3.json()
        assert body3["verdict"] == "Synthetic"
        assert body3["graph_summary"]["conflict_count"] >= 1

        # 6. History & Detail lookup
        hist_resp = client.get("/history?limit=10")
        assert hist_resp.status_code == 200
        hist = hist_resp.json()
        assert hist["count"] >= 6

        detail_resp = client.get(f"/history/{body1['submission_uid']}")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["verdict"] == "Authentic"

        # 7. Claims & Samples endpoints
        claims_resp = client.get("/claims")
        assert claims_resp.status_code == 200
        assert claims_resp.json()["count"] >= 14

        samples_resp = client.get("/samples")
        assert samples_resp.status_code == 200
        assert len(samples_resp.json()["items"]) == 4


def test_evaluate_dataset_benchmark() -> None:
    report = evaluate_dataset(save_samples=False)
    assert report["total_samples"] == 24
    assert report["accuracy"] >= 0.85
    assert report["macro_f1"] >= 0.85
    for lbl in ("Authentic", "Manipulated", "Synthetic", "Unverifiable"):
        assert report["per_class"][lbl]["support"] == 6
