"""Helper generators and Phase 3 tests for multimodal analyzers & pipeline."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image, PngImagePlugin

from app.analyzers import analyze_metadata, analyze_text, analyze_vision
from app.db.seed import seed_database
from app.pipeline import AuthenticityPipeline


def _make_camera_jpeg_bytes(seed: int = 42) -> bytes:
    """Create a realistic noisy natural texture JPEG with genuine camera EXIF."""
    rng = np.random.default_rng(seed)
    base = np.zeros((256, 256, 3), dtype=np.float32)
    yy, xx = np.mgrid[0:256, 0:256]
    base[:, :, 0] = 90 + 45 * np.sin(xx / 28.0) + rng.normal(0, 5.5, (256, 256))
    base[:, :, 1] = 115 + 35 * np.cos(yy / 31.0) + rng.normal(0, 5.0, (256, 256))
    base[:, :, 2] = 105 + 30 * np.sin((xx + yy) / 40.0) + rng.normal(0, 5.5, (256, 256))
    arr = np.clip(base, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")

    exif = Image.Exif()
    exif[0x010F] = "Canon"
    exif[0x0110] = "EOS R6"
    exif[0x9003] = "2026:11:01 10:15:30"

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90, exif=exif.tobytes())
    return buf.getvalue()


def _make_manipulated_splice_jpeg_bytes(seed: int = 7) -> bytes:
    """Create a JPEG with an abrupt high-residual spliced region + Photoshop EXIF."""
    rng = np.random.default_rng(seed)
    base = np.full((256, 256, 3), 120.0, dtype=np.float32) + rng.normal(0, 4.0, (256, 256, 3))
    base = np.clip(base, 0, 255).astype(np.uint8)
    bg_img = Image.fromarray(base, mode="RGB")
    # Recompress background heavily first so original regions have low Q90 residual
    tmp = io.BytesIO()
    bg_img.save(tmp, format="JPEG", quality=90)
    tmp.seek(0)
    bg_arr = np.asarray(Image.open(tmp), dtype=np.float32)

    # Paste a sharp high-frequency checkerboard-like patch saved fresh so Q90 residual spikes there
    patch = rng.integers(0, 255, size=(72, 72, 3), dtype=np.uint8)
    bg_arr[80:152, 90:162, :] = patch
    spliced_img = Image.fromarray(np.clip(bg_arr, 0, 255).astype(np.uint8), mode="RGB")

    exif = Image.Exif()
    exif[0x0131] = "Adobe Photoshop 26.0"
    buf = io.BytesIO()
    # Save as PNG or high-quality JPEG so the spliced patch differs starkly from Q90 background
    spliced_img.save(buf, format="PNG")
    return buf.getvalue()


def _make_synthetic_ai_png_bytes() -> bytes:
    """Create a smooth periodic 512x512 PNG carrying Stable Diffusion metadata."""
    yy, xx = np.mgrid[0:512, 0:512]
    # Smooth gradient + subtle high-frequency periodic grid (upsampler artifact)
    r = 128 + 60 * np.sin(xx / 60.0) + 18 * np.sin(xx * 1.1) * np.cos(yy * 1.1)
    g = 120 + 55 * np.cos(yy / 55.0) + 18 * np.sin(xx * 1.1) * np.cos(yy * 1.1)
    b = 150 + 40 * np.sin((xx + yy) / 70.0)
    arr = np.stack([r, g, b], axis=-1)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

    pnginfo = PngImagePlugin.PngInfo()
    pnginfo.add_text("parameters", "futuristic glass bridge\nSteps: 30, Sampler: Euler a, CFG scale: 7")
    buf = io.BytesIO()
    img.save(buf, format="PNG", pnginfo=pnginfo)
    return buf.getvalue()


def test_analyzers_individual_outputs(tmp_path: Path) -> None:
    db_path = tmp_path / "analyzers.db"
    seed_database(db_path, include_sample_submissions=False)

    cam_bytes = _make_camera_jpeg_bytes()
    meta_res = analyze_metadata({"media_bytes": cam_bytes})
    assert meta_res["status"] == "completed"
    assert any(s["signal_key"] == "meta.exif_camera_present" for s in meta_res["signals"])

    vis_res = analyze_vision({"media_bytes": cam_bytes})
    assert vis_res["status"] == "completed"
    assert any(s["polarity"] == "authentic" for s in vis_res["signals"])

    txt_res = analyze_text(
        {
            "claim_text": "NASA James Webb Space Telescope captured deep field infrared galaxies in SMACS 0723.",
            "db_path": db_path,
            "media_bytes": cam_bytes,
        }
    )
    assert txt_res["status"] == "completed"
    assert any(s["signal_key"] == "text.reference_corroboration" for s in txt_res["signals"])


def test_pipeline_verdicts_and_cache_dedup(tmp_path: Path) -> None:
    db_path = tmp_path / "pipeline.db"
    seed_database(db_path, include_sample_submissions=False)
    pipeline = AuthenticityPipeline(db_path=db_path)

    # 1. Authentic multimodal submission
    auth_res = pipeline.analyze(
        media_bytes=_make_camera_jpeg_bytes(),
        claim_text="NASA James Webb Space Telescope captured deep field infrared galaxies in SMACS 0723.",
        filename="jwst_capture.jpg",
    )
    assert auth_res["verdict"] == "Authentic"
    assert auth_res["cache_hit"] is False
    assert [s["stage"] for s in auth_res["stage_trace"]] == ["metadata", "vision", "text"]

    # Repeat identical request -> SHA-256 cache hit!
    auth_cached = pipeline.analyze(
        media_bytes=_make_camera_jpeg_bytes(),
        claim_text="NASA James Webb Space Telescope captured deep field infrared galaxies in SMACS 0723.",
        filename="jwst_capture.jpg",
    )
    assert auth_cached["cache_hit"] is True
    assert auth_cached["sha256_hash"] == auth_res["sha256_hash"]

    # 2. Manipulated spliced image
    manip_res = pipeline.analyze(
        media_bytes=_make_manipulated_splice_jpeg_bytes(),
        claim_text="Spliced protest crowd photo cloned foreground demonstrators to inflate attendance count.",
        filename="crowd_spliced.png",
    )
    assert manip_res["verdict"] == "Manipulated"

    # 3. Synthetic AI image + conflicting raw-photo claim (triggers SignalGraph conflict!)
    synth_res = pipeline.analyze(
        media_bytes=_make_synthetic_ai_png_bytes(),
        claim_text="Unedited raw camera original photo of futuristic solar bridge.",
        filename="ai_bridge.png",
    )
    assert synth_res["verdict"] == "Synthetic"
    assert synth_res["graph_summary"]["conflict_count"] >= 1
    assert synth_res["uncertainty"] > auth_res["uncertainty"]

    # 4. Unverifiable ambiguous text-only claim
    unverif_res = pipeline.analyze(
        media_bytes=b"",
        claim_text="Someone saw a green truck parked outside a bakery yesterday afternoon.",
        filename="",
    )
    assert unverif_res["verdict"] == "Unverifiable"
