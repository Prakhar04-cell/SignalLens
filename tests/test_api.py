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
        assert health_data["opencv_available"] is True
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
        assert body1["forensics"]["opencv_available"] is True
        assert "laplacian_variance" in body1["forensics"]["metrics"]
        assert body1["forensics"]["overlays"]["ela_heatmap_data_url"].startswith("data:image/")
        assert body1["forensics"]["overlays"]["canny_edges_data_url"].startswith("data:image/")
        assert body1["forensics"]["overlays"]["fft_spectrum_data_url"].startswith("data:image/")
        assert "EXIF/Container" in body1["summary"]
        assert "Vision/OpenCV" in body1["summary"]
        assert len(body1["graph_summary"]["nodes"]) >= 3
        assert len(body1["graph_summary"]["edges"]) >= 1
        assert isinstance(body1["graph_summary"]["adjacency_list"], dict)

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
        detail_json = detail_resp.json()
        assert detail_json["verdict"] == "Authentic"
        assert detail_json["forensics"]["overlays"]["anomaly_overlay_data_url"].startswith("data:image/")

        # History query filter & lightweight list stripping overlays
        q_resp = client.get("/history?q=jwst")
        assert q_resp.status_code == 200
        assert q_resp.json()["count"] >= 1
        assert q_resp.json()["items"][0]["forensics"].get("overlays", {}) == {}

        # 7. Claims & Samples endpoints
        claims_resp = client.get("/claims")
        assert claims_resp.status_code == 200
        assert claims_resp.json()["count"] >= 14

        samples_resp = client.get("/samples")
        assert samples_resp.status_code == 200
        assert len(samples_resp.json()["items"]) == 4


def test_pdf_forensic_certificate_endpoints_and_visualizer_payload(tmp_path: Path) -> None:
    db_path = tmp_path / "pdf_test.db"
    app = create_app(db_path=db_path, seed_startup=True)

    with TestClient(app) as client:
        ai_bytes = _make_synthetic_ai_png_bytes()
        analyze_resp = client.post(
            "/analyze",
            files={"file": ("ai_render.png", ai_bytes, "image/png")},
            data={"claim_text": "Unedited raw camera original photo."},
        )
        assert analyze_resp.status_code == 200
        report = analyze_resp.json()
        uid = report["submission_uid"]

        # Visualizer payload integrity
        g = report["graph_summary"]
        assert g["node_count"] == len(g["nodes"])
        assert g["conflict_count"] >= 1
        assert any(e["relation"] == "conflicts_with" for e in g["edges"])
        assert report["cache_lookup_ms"] >= 0.0

        # GET /submissions/{uid}/pdf
        pdf_resp = client.get(f"/submissions/{uid}/pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"].startswith("application/pdf")
        assert f"signallens-{uid}.pdf" in pdf_resp.headers.get("content-disposition", "")
        pdf_bytes = pdf_resp.content
        assert pdf_bytes.startswith(b"%PDF-1.4")
        assert pdf_bytes.strip().endswith(b"%%EOF")
        assert b"SIGNALLENS - FORENSIC VERIFICATION CERTIFICATE" in pdf_bytes
        assert uid.encode("ascii") in pdf_bytes
        assert b"Laplacian Variance" in pdf_bytes

        # Missing submission returns 404
        missing_resp = client.get("/submissions/sub-does-not-exist/pdf")
        assert missing_resp.status_code == 404

        # POST /reports/pdf directly from JSON report payload
        post_pdf = client.post("/reports/pdf", json=report)
        assert post_pdf.status_code == 200
        assert post_pdf.content.startswith(b"%PDF-1.4")
        assert b"SYNTHETIC" in post_pdf.content

        bad_pdf = client.post("/reports/pdf", json={})
        assert bad_pdf.status_code == 400


def test_evaluate_dataset_benchmark() -> None:
    report = evaluate_dataset(save_samples=False)
    assert report["total_samples"] == 24
    assert report["accuracy"] >= 0.85
    assert report["macro_f1"] >= 0.85
    for lbl in ("Authentic", "Manipulated", "Synthetic", "Unverifiable"):
        assert report["per_class"][lbl]["support"] == 6
