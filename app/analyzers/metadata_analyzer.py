"""Metadata forensic analyzer (Stage 1 of FIFO queue).

Inspects image headers, EXIF camera tags, PNG text chunks, software markers,
and classic generative canvas dimensions using Pillow without crashing on
stripped or malformed metadata.
"""

from __future__ import annotations

import io
from typing import Any

from PIL import ExifTags, Image


AI_METADATA_MARKERS = (
    "stable diffusion",
    "midjourney",
    "dall-e",
    "dalle",
    "comfyui",
    "automatic1111",
    "novelai",
    "sdxl",
    "flux",
    "imagen",
    "firefly",
    "ai generated",
    "ai-generated",
    "synthetic",
    "steps:",
    "cfg scale:",
    "negative prompt",
)

EDITOR_MARKERS = (
    "photoshop",
    "adobe",
    "gimp",
    "lightroom",
    "affinity",
    "snapseed",
    "picsart",
    "canva",
    "pixelmator",
    "paint.net",
    "edited",
)

CLASSIC_DIFFUSION_SIZES = {
    (512, 512),
    (512, 768),
    (768, 512),
    (768, 768),
    (896, 1152),
    (1152, 896),
    (1024, 1024),
    (1024, 1792),
    (1792, 1024),
}


def _make_signal(
    signal_key: str,
    label: str,
    polarity: str,
    score: float,
    weight: float,
    detail: str,
) -> dict[str, Any]:
    s = round(max(0.0, min(1.0, score)), 4)
    w = round(max(0.0, min(1.0, weight)), 4)
    return {
        "signal_key": signal_key,
        "modality": "metadata",
        "label": label,
        "polarity": polarity,
        "score": s,
        "weight": w,
        "contribution": round(s * w, 4),
        "detail": detail,
    }


def _extract_exif_dict(img: Image.Image) -> dict[str, str]:
    """Safely extract readable EXIF tag name -> value strings."""
    parsed: dict[str, str] = {}
    try:
        exif = img.getexif()
        if not exif:
            return parsed
        for tag_id, value in exif.items():
            name = ExifTags.TAGS.get(tag_id, str(tag_id))
            parsed[str(name)] = str(value).strip()
        # Attempt to read Sub-IFD (ExifOffset) tags like DateTimeOriginal, ExposureTime
        if 0x8769 in exif:
            sub_ifd = exif.get_ifd(0x8769)
            for tag_id, value in sub_ifd.items():
                name = ExifTags.TAGS.get(tag_id, str(tag_id))
                parsed[str(name)] = str(value).strip()
    except Exception:
        return parsed
    return parsed


def analyze_metadata(context: dict[str, Any]) -> dict[str, Any]:
    """Queue stage handler for image container & EXIF metadata forensics."""
    media_bytes: bytes = context.get("media_bytes") or b""
    if not media_bytes:
        return {
            "status": "skipped",
            "signals": [],
            "detail": "No image payload supplied; metadata stage skipped.",
        }

    try:
        with Image.open(io.BytesIO(media_bytes)) as img:
            img_format = (img.format or "UNKNOWN").upper()
            width, height = img.size
            info_items = {
                str(k): str(v).strip()
                for k, v in (img.info or {}).items()
                if isinstance(v, (str, bytes, int, float))
            }
            exif_tags = _extract_exif_dict(img)
    except Exception as exc:
        sig = _make_signal(
            "meta.invalid_container",
            "Unreadable image container",
            "unverifiable",
            0.75,
            0.80,
            f"Could not parse image container metadata ({exc}).",
        )
        return {
            "status": "completed",
            "signals": [sig],
            "detail": "Image container unreadable; emitted unverifiable signal.",
        }

    context["image_meta"] = {
        "format": img_format,
        "width": width,
        "height": height,
        "exif_count": len(exif_tags),
        "info_keys": list(info_items.keys()),
    }

    combined_text = " ".join(
        [f"{k}:{v}" for k, v in exif_tags.items()]
        + [f"{k}:{v}" for k, v in info_items.items()]
    ).lower()

    signals: list[dict[str, Any]] = []

    ai_hits = [m for m in AI_METADATA_MARKERS if m in combined_text]
    if ai_hits:
        signals.append(
            _make_signal(
                "meta.ai_generator_marker",
                "Generative AI provenance marker",
                "synthetic",
                0.94,
                0.95,
                f"Detected generative metadata keyword(s): {', '.join(ai_hits[:3])}.",
            )
        )

    editor_hits = [m for m in EDITOR_MARKERS if m in combined_text]
    if editor_hits:
        signals.append(
            _make_signal(
                "meta.editor_software",
                "Raster image editor signature",
                "manipulated",
                0.86,
                0.85,
                f"Detected post-processing software tag(s): {', '.join(editor_hits[:3])}.",
            )
        )

    has_camera_make = bool(exif_tags.get("Make") or exif_tags.get("Model"))
    has_capture_params = any(
        k in exif_tags for k in ("DateTimeOriginal", "ExposureTime", "FNumber", "ISOSpeedRatings")
    )

    if has_camera_make and not ai_hits and not editor_hits:
        camera_desc = " ".join(
            x for x in (exif_tags.get("Make", ""), exif_tags.get("Model", "")) if x
        ).strip()
        score = 0.88 if has_capture_params else 0.74
        signals.append(
            _make_signal(
                "meta.exif_camera_present",
                "Consistent camera EXIF provenance",
                "authentic",
                score,
                0.84,
                f"Camera EXIF present ({camera_desc or 'Camera'})"
                + (" with capture exposure telemetry." if has_capture_params else "."),
            )
        )
    elif not exif_tags and not ai_hits and not editor_hits:
        signals.append(
            _make_signal(
                "meta.exif_stripped",
                "Missing camera EXIF metadata",
                "unverifiable",
                0.48,
                0.45,
                f"{img_format} ({width}x{height}) contains no camera EXIF headers (common in web/screenshots or AI exports).",
            )
        )

    if (width, height) in CLASSIC_DIFFUSION_SIZES and not has_camera_make:
        signals.append(
            _make_signal(
                "meta.diffusion_aspect_canvas",
                "Standard diffusion output dimensions",
                "synthetic",
                0.62,
                0.60,
                f"Resolution {width}x{height} without camera EXIF matches standard generative model output.",
            )
        )

    return {
        "status": "completed",
        "signals": signals,
        "detail": f"Parsed {img_format} {width}x{height} ({len(exif_tags)} EXIF tags).",
    }
