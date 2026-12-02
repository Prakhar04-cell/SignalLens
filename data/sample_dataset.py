"""Labelled multimodal evaluation dataset generator for SignalLens.

Generates 24 deterministic samples across all 4 authenticity classes:
  - Authentic (6)
  - Manipulated (6)
  - Synthetic (6)
  - Unverifiable (6)

All samples are built purely in memory/on-disk with Pillow + NumPy so `evaluate.py`
runs reproducibly offline and on low-RAM EC2 instances without external downloads.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, PngImagePlugin


@dataclass(frozen=True)
class EvalSample:
    sample_id: str
    expected_verdict: str
    filename: str
    media_bytes: bytes
    claim_text: str
    category_note: str


def _camera_jpeg(
    seed: int,
    make: str = "Nikon",
    model: str = "Z6 II",
    quality: int = 91,
    size: tuple[int, int] = (280, 220),
) -> bytes:
    rng = np.random.default_rng(seed)
    h, w = size[1], size[0]
    yy, xx = np.mgrid[0:h, 0:w]
    arr = np.zeros((h, w, 3), dtype=np.float32)
    arr[:, :, 0] = 95 + 42 * np.sin(xx / 24.0) + rng.normal(0, 5.4, (h, w))
    arr[:, :, 1] = 112 + 38 * np.cos(yy / 29.0) + rng.normal(0, 5.1, (h, w))
    arr[:, :, 2] = 104 + 34 * np.sin((xx + yy) / 36.0) + rng.normal(0, 5.3, (h, w))

    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")
    exif = Image.Exif()
    exif[0x010F] = make
    exif[0x0110] = model
    exif[0x9003] = "2026:10:15 14:22:05"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, exif=exif.tobytes())
    return buf.getvalue()


def _spliced_image(seed: int, with_editor_exif: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    base = np.full((256, 256, 3), 122.0, dtype=np.float32) + rng.normal(0, 3.8, (256, 256, 3))
    bg = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB")
    tmp = io.BytesIO()
    bg.save(tmp, format="JPEG", quality=88)
    tmp.seek(0)
    bg_arr = np.asarray(Image.open(tmp), dtype=np.float32)

    # Paste high-contrast spliced region that exhibits strong localized ELA + noise discontinuity
    patch = rng.integers(0, 255, size=(76, 76, 3), dtype=np.uint8)
    bg_arr[72:148, 84:160, :] = patch
    out_img = Image.fromarray(np.clip(bg_arr, 0, 255).astype(np.uint8), mode="RGB")
    buf = io.BytesIO()
    if with_editor_exif:
        exif = Image.Exif()
        exif[0x0131] = "Adobe Photoshop 26.0"
        out_img.save(buf, format="JPEG", quality=96, exif=exif.tobytes())
    else:
        out_img.save(buf, format="PNG")
    return buf.getvalue()


def _synthetic_image(
    seed: int,
    size: tuple[int, int] = (512, 512),
    with_ai_meta: bool = True,
    periodic_freq: float = 1.15,
) -> bytes:
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    phase = (seed % 7) * 0.3
    r = 128 + 64 * np.sin(xx / 52.0 + phase) + 20 * np.sin(xx * periodic_freq) * np.cos(yy * periodic_freq)
    g = 118 + 56 * np.cos(yy / 48.0 + phase) + 20 * np.sin(xx * periodic_freq) * np.cos(yy * periodic_freq)
    b = 148 + 42 * np.sin((xx + yy) / 65.0)
    arr = np.stack([r, g, b], axis=-1)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGB")

    buf = io.BytesIO()
    if with_ai_meta:
        pnginfo = PngImagePlugin.PngInfo()
        pnginfo.add_text(
            "parameters",
            "hyperrealistic scene\nSteps: 32, Sampler: DPM++ 2M, CFG scale: 7.5, Model: SDXL",
        )
        img.save(buf, format="PNG", pnginfo=pnginfo)
    else:
        img.save(buf, format="PNG")
    return buf.getvalue()


def _blank_low_entropy_png(shade: int = 128) -> bytes:
    arr = np.full((128, 128, 3), shade, dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def build_labelled_dataset(save_dir: Path | None = None) -> list[EvalSample]:
    """Return 24 deterministic labelled multimodal samples across 4 classes."""
    samples: list[EvalSample] = [
        # --- Authentic (6) ---
        EvalSample(
            "auth-01",
            "Authentic",
            "jwst_smacs_field.jpg",
            _camera_jpeg(101, "NASA", "NIRCam"),
            "NASA James Webb Space Telescope captured deep field infrared galaxies in SMACS 0723.",
            "Camera EXIF + natural noise + verified reference claim",
        ),
        EvalSample(
            "auth-02",
            "Authentic",
            "sentinel_delta.jpg",
            _camera_jpeg(102, "ESA", "Sentinel-2"),
            "ESA Sentinel-2 satellite imagery shows seasonal river delta sediment flow in Bangladesh.",
            "Verified earth observation claim + authentic image texture",
        ),
        EvalSample(
            "auth-03",
            "Authentic",
            "cern_detector.jpg",
            _camera_jpeg(103, "Canon", "EOS R5"),
            "CERN Large Hadron Collider Run 3 recorded proton-proton collisions at 13.6 TeV.",
            "Camera EXIF + verified physics bulletin claim",
        ),
        EvalSample(
            "auth-04",
            "Authentic",
            "noaa_buoy_storm.jpg",
            _camera_jpeg(104, "Sony", "A7 IV"),
            "Official meteorological buoy stations recorded category 4 wind speeds before coastal landfall.",
            "Camera EXIF + verified weather archive claim",
        ),
        EvalSample(
            "auth-05",
            "Authentic",
            "field_camera_only.jpg",
            _camera_jpeg(105, "Fujifilm", "X-T5"),
            "",
            "Image-only camera capture with genuine EXIF and natural sensor noise",
        ),
        EvalSample(
            "auth-06",
            "Authentic",
            "street_camera_unclaimed.jpg",
            _camera_jpeg(106, "Apple", "iPhone 16 Pro"),
            "Unedited raw camera photo captured along the harbor walkway.",
            "Camera EXIF + uniform ELA + natural sensor noise",
        ),
        # --- Manipulated (6) ---
        EvalSample(
            "manip-01",
            "Manipulated",
            "protest_spliced.png",
            _spliced_image(201, with_editor_exif=False),
            "Spliced protest crowd photo cloned foreground demonstrators to inflate attendance count.",
            "ELA spike + noise jump + manipulated_context claim match",
        ),
        EvalSample(
            "manip-02",
            "Manipulated",
            "houston_shark_hoax.jpg",
            _spliced_image(202, with_editor_exif=True),
            "Viral photo of a shark swimming down a flooded Houston highway after hurricane.",
            "Photoshop EXIF + ELA splice + debunked viral hoax match",
        ),
        EvalSample(
            "manip-03",
            "Manipulated",
            "curfew_banner_edit.jpg",
            _spliced_image(203, with_editor_exif=True),
            "Doctored press conference screenshot inserts fabricated emergency curfew banner onto broadcast.",
            "Photoshop EXIF + splice + broadcast tampering claim",
        ),
        EvalSample(
            "manip-04",
            "Manipulated",
            "recontextualized_rubble.png",
            _spliced_image(204, with_editor_exif=False),
            "Old 2014 earthquake rubble photograph re-uploaded and relabeled as breaking infrastructure collapse.",
            "Spliced visual artifacts + recontextualized archive match",
        ),
        EvalSample(
            "manip-05",
            "Manipulated",
            "splice_image_only.png",
            _spliced_image(205, with_editor_exif=False),
            "",
            "Image-only localized splice detected via ELA and noise discontinuity",
        ),
        EvalSample(
            "manip-06",
            "Manipulated",
            "deceptive_raw_splice.jpg",
            _spliced_image(206, with_editor_exif=True),
            "Unedited raw camera original photo from downtown press briefing.",
            "Cross-modal conflict: raw claim contradicted by Photoshop EXIF & ELA spike",
        ),
        # --- Synthetic (6) ---
        EvalSample(
            "synth-01",
            "Synthetic",
            "pentagon_ai.png",
            _synthetic_image(301, (512, 512), with_ai_meta=True),
            "Diffusion-synthesized explosion near Pentagon building circulated with fabricated breaking alert.",
            "AI PNG metadata + FFT spectral peaks + synthetic registry match",
        ),
        EvalSample(
            "synth-02",
            "Synthetic",
            "solar_bridge_sdxl.png",
            _synthetic_image(302, (512, 512), with_ai_meta=True),
            "Stable Diffusion hyper-realistic futuristic solar bridge renders circulated as real engineering site.",
            "SDXL metadata + FFT peaks + synthetic match",
        ),
        EvalSample(
            "synth-03",
            "Synthetic",
            "pope_puffer_mj.png",
            _synthetic_image(303, (768, 768), with_ai_meta=True),
            "AI-generated Midjourney portrait depicts fictional Pope wearing designer puffer jacket.",
            "768x768 diffusion size + AI metadata + registry match",
        ),
        EvalSample(
            "synth-04",
            "Synthetic",
            "flood_hallucination.png",
            _synthetic_image(304, (512, 512), with_ai_meta=False),
            "Generative neural upscaler hallucinated street signage text in synthetic urban flooding image.",
            "Stripped metadata + FFT peaks + synthetic registry match",
        ),
        EvalSample(
            "synth-05",
            "Synthetic",
            "synthetic_image_only.png",
            _synthetic_image(305, (512, 512), with_ai_meta=True),
            "",
            "Image-only diffusion metadata + periodic FFT anomaly",
        ),
        EvalSample(
            "synth-06",
            "Synthetic",
            "deceptive_raw_synthetic.png",
            _synthetic_image(306, (512, 512), with_ai_meta=True),
            "Unedited raw camera original photo taken on street.",
            "Cross-modal conflict: raw claim contradicted by SDXL metadata & FFT anomaly",
        ),
        # --- Unverifiable (6) ---
        EvalSample(
            "unv-01",
            "Unverifiable",
            "",
            b"",
            "Local town council debated parking permit revisions on Tuesday evening.",
            "Text-only novel claim with no matching reference_claims",
        ),
        EvalSample(
            "unv-02",
            "Unverifiable",
            "",
            b"",
            "Anonymous social post alleges unusual traffic delays near eastern highway overpass.",
            "Text-only ambiguous report",
        ),
        EvalSample(
            "unv-03",
            "Unverifiable",
            "solid_gray.png",
            _blank_low_entropy_png(128),
            "Unverified screenshot shared without source attribution or timestamp.",
            "Low-entropy blank frame + unmatched claim",
        ),
        EvalSample(
            "unv-04",
            "Unverifiable",
            "solid_dark.png",
            _blank_low_entropy_png(42),
            "",
            "Image-only low-entropy uniform frame",
        ),
        EvalSample(
            "unv-05",
            "Unverifiable",
            "",
            b"",
            "Witness claims loud metallic sound heard near warehouse district.",
            "Text-only unverified rumor",
        ),
        EvalSample(
            "unv-06",
            "Unverifiable",
            "solid_bright.png",
            _blank_low_entropy_png(220),
            "Unconfirmed rumor regarding ferry schedule postponement.",
            "Low-entropy frame + unmatched claim",
        ),
    ]

    if save_dir is not None:
        save_dir.mkdir(parents=True, exist_ok=True)
        for sample in samples:
            if sample.media_bytes and sample.filename:
                (save_dir / sample.filename).write_bytes(sample.media_bytes)

    return samples
