"""Additional edge-case tests for visual forensics, metadata, text fallback, and API guards."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from app.analyzers.metadata_analyzer import analyze_metadata
from app.analyzers.text_analyzer import SemanticClaimIndex
from app.analyzers.vision_analyzer import analyze_vision
from app.db.seed import seed_database
from app.main import create_app


def test_corrupted_image_does_not_crash() -> None:
    bad_bytes = b"not-a-valid-image-payload"
    meta = analyze_metadata({"media_bytes": bad_bytes})
    vis = analyze_vision({"media_bytes": bad_bytes})
    assert meta["signals"][0]["polarity"] == "unverifiable"
    assert vis["signals"][0]["polarity"] == "unverifiable"


def test_smooth_synthetic_image_without_metadata_detected() -> None:
    yy, xx = np.mgrid[0:512, 0:512]
    # Completely smooth noise-free gradient synthesis
    r = 120 + 70 * np.sin(xx / 45.0)
    g = 110 + 60 * np.cos(yy / 50.0)
    b = 140 + 50 * np.sin((xx + yy) / 60.0)
    arr = np.stack([r, g, b], axis=-1)
    buf = io.BytesIO()
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB").save(buf, format="PNG")
    vis = analyze_vision({"media_bytes": buf.getvalue()})
    assert any(s["signal_key"] == "vision.over_smoothed_synthesis" for s in vis["signals"])


def test_photoshop_jpeg_exif_detected() -> None:
    arr = np.full((128, 128, 3), 100, dtype=np.uint8)
    exif = Image.Exif()
    exif[0x0131] = "Adobe Photoshop 26.0"
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="JPEG", exif=exif.tobytes())
    meta = analyze_metadata({"media_bytes": buf.getvalue()})
    assert any(s["signal_key"] == "meta.editor_software" for s in meta["signals"])


def test_text_index_falls_back_gracefully_when_ml_enabled_missing_pkgs(
    tmp_path: Path, monkeypatch
) -> None:
    from dataclasses import replace
    from app.analyzers import text_analyzer
    from app.config import settings

    monkeypatch.setattr(text_analyzer, "settings", replace(settings, enable_heavy_ml=True))
    db_path = tmp_path / "fallback.db"
    seed_database(db_path, include_sample_submissions=False)
    idx = SemanticClaimIndex(db_path=db_path)
    assert idx.backend in {"numpy-tfidf", "sentence-transformers+faiss"}
    matches = idx.query("James Webb infrared galaxies SMACS 0723")
    assert len(matches) >= 1
    assert matches[0]["claim_uid"] == "ref-001"


def test_frontend_routes_and_bypass_cache(tmp_path: Path) -> None:
    db_path = tmp_path / "ui_api.db"
    app = create_app(db_path=db_path, seed_startup=True)
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "SignalLens" in root.text

        css = client.get("/static/styles.css")
        assert css.status_code == 200

        js = client.get("/static/app.js")
        assert js.status_code == 200

        r1 = client.post("/analyze", data={"claim_text": "Unattributed local event."})
        assert r1.status_code == 200
        assert r1.json()["cache_hit"] is False

        r2 = client.post(
            "/analyze",
            data={"claim_text": "Unattributed local event.", "bypass_cache": "true"},
        )
        assert r2.status_code == 200
        assert r2.json()["cache_hit"] is False
