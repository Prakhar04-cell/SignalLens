"""Visual forensic analyzer (Stage 2 of FIFO queue).

Uses pure Pillow + NumPy (no GPU, no heavy PyTorch/OpenCV runtime) to evaluate:
  1. Error Level Analysis (ELA) spatial block variance for splicing/tampering
  2. High-pass Laplacian sensor noise floor & block noise consistency
  3. 2D FFT spectral peak analysis for periodic generative/upsampling artifacts
  4. Pixel entropy check to flag blank/low-information uploads as unverifiable
"""

from __future__ import annotations

import io
from typing import Any

import numpy as np
from PIL import Image

from app.analyzers.opencv_forensics import extract_opencv_forensics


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
        "modality": "vision",
        "label": label,
        "polarity": polarity,
        "score": s,
        "weight": w,
        "contribution": round(s * w, 4),
        "detail": detail,
    }


def _compute_ela_map_and_metrics(rgb_img: Image.Image) -> tuple[float, float, float, np.ndarray]:
    """Perform JPEG Error Level Analysis (Q=90) and return metrics + spatial map.

    Returns (outlier_ratio, delta_peak, mean_residual, diff_map).
    """
    buf = io.BytesIO()
    rgb_img.save(buf, format="JPEG", quality=90)
    buf.seek(0)
    with Image.open(buf) as recomp:
        recomp_arr = np.asarray(recomp.convert("RGB"), dtype=np.float32)

    orig_arr = np.asarray(rgb_img, dtype=np.float32)
    diff = np.abs(orig_arr - recomp_arr).mean(axis=2)  # H x W

    h, w = diff.shape
    grid_rows = max(4, min(8, h // 16))
    grid_cols = max(4, min(8, w // 16))
    bh = max(1, h // grid_rows)
    bw = max(1, w // grid_cols)

    block_means: list[float] = []
    for r in range(grid_rows):
        for c in range(grid_cols):
            patch = diff[r * bh : (r + 1) * bh, c * bw : (c + 1) * bw]
            if patch.size > 0:
                block_means.append(float(patch.mean()))

    if not block_means:
        return 1.0, 0.0, float(diff.mean()), diff

    arr_blocks = np.array(block_means, dtype=np.float32)
    median_b = float(np.median(arr_blocks))
    max_b = float(np.max(arr_blocks))
    p95_b = float(np.percentile(arr_blocks, 95))
    outlier_ratio = (p95_b + 0.5) / (median_b + 0.5)
    delta_peak = max_b - median_b
    return outlier_ratio, delta_peak, float(diff.mean()), diff


def _compute_ela_metrics(rgb_img: Image.Image) -> tuple[float, float, float]:
    """Backwards-compatible ELA metric helper returning (outlier_ratio, delta_peak, mean)."""
    ratio, delta, mean_val, _ = _compute_ela_map_and_metrics(rgb_img)
    return ratio, delta, mean_val


def _compute_noise_metrics(gray: np.ndarray) -> tuple[float, float]:
    """Compute Laplacian high-pass noise MAD and spatial block CV."""
    if gray.shape[0] < 16 or gray.shape[1] < 16:
        return 0.0, 0.0

    lap = (
        4.0 * gray[1:-1, 1:-1]
        - gray[:-2, 1:-1]
        - gray[2:, 1:-1]
        - gray[1:-1, :-2]
        - gray[1:-1, 2:]
    )
    abs_lap = np.abs(lap)
    global_mad = float(np.median(abs_lap))

    h, w = abs_lap.shape
    rows, cols = 6, 6
    bh, bw = max(1, h // rows), max(1, w // cols)
    block_mads: list[float] = []
    for r in range(rows):
        for c in range(cols):
            patch = abs_lap[r * bh : (r + 1) * bh, c * bw : (c + 1) * bw]
            if patch.size > 0:
                block_mads.append(float(np.median(patch)))

    if not block_mads:
        return global_mad, 0.0

    b_arr = np.array(block_mads, dtype=np.float32)
    b_med = float(np.median(b_arr))
    b_p95 = float(np.percentile(b_arr, 95))
    noise_jump_ratio = (b_p95 + 0.25) / (b_med + 0.25)
    return global_mad, noise_jump_ratio


def _compute_fft_map_and_zscore(gray: np.ndarray) -> tuple[float, np.ndarray | None]:
    """Compute 2D FFT log-magnitude spectrum and off-axis periodic peak z-score."""
    target_h = min(256, gray.shape[0])
    target_w = min(256, gray.shape[1])
    if target_h < 32 or target_w < 32:
        return 0.0, None

    # Center crop up to 256x256
    y0 = (gray.shape[0] - target_h) // 2
    x0 = (gray.shape[1] - target_w) // 2
    patch = gray[y0 : y0 + target_h, x0 : x0 + target_w].astype(np.float32)
    patch -= float(patch.mean())

    win_y = np.hanning(target_h)[:, None]
    win_x = np.hanning(target_w)[None, :]
    windowed = patch * (win_y * win_x)

    spectrum = np.fft.fftshift(np.fft.fft2(windowed))
    mag = np.log1p(np.abs(spectrum))

    cy, cx = target_h // 2, target_w // 2
    yy, xx = np.ogrid[:target_h, :target_w]
    dist = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
    radius = min(cy, cx)

    # Mid-to-high frequency annulus, excluding horizontal/vertical cross axes
    annulus = (
        (dist >= 0.22 * radius)
        & (dist <= 0.88 * radius)
        & (np.abs(yy - cy) > 3)
        & (np.abs(xx - cx) > 3)
    )
    vals = mag[annulus]
    if vals.size < 32:
        return 0.0, mag

    med = float(np.median(vals))
    mad = float(np.median(np.abs(vals - med))) * 1.4826
    scale = max(mad, float(np.std(vals)), 1e-5)
    top_count = min(8, vals.size)
    top_mean = float(np.mean(np.partition(vals, -top_count)[-top_count:]))
    return (top_mean - med) / scale, mag


def _compute_fft_peak_zscore(gray: np.ndarray) -> float:
    """Measure anomalous off-axis periodic peaks in 2D FFT log-magnitude spectrum."""
    zscore, _ = _compute_fft_map_and_zscore(gray)
    return zscore


def analyze_vision(context: dict[str, Any]) -> dict[str, Any]:
    """Queue stage handler for pixel-level visual forensics."""
    media_bytes: bytes = context.get("media_bytes") or b""
    if not media_bytes:
        return {
            "status": "skipped",
            "signals": [],
            "detail": "No image payload supplied; vision stage skipped.",
        }

    try:
        with Image.open(io.BytesIO(media_bytes)) as raw_img:
            rgb_img = raw_img.convert("RGB")
            # Resize overly large images while keeping forensics fast on CPU
            max_side = 512
            if max(rgb_img.size) > max_side:
                rgb_img.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
    except Exception as exc:
        return {
            "status": "completed",
            "signals": [
                _make_signal(
                    "vision.decode_error",
                    "Image pixel decode failure",
                    "unverifiable",
                    0.75,
                    0.80,
                    f"Unable to decode pixels for visual forensics ({exc}).",
                )
            ],
            "detail": "Pixel decoding failed; emitted unverifiable signal.",
        }

    arr_u8 = np.asarray(rgb_img, dtype=np.uint8)
    arr = arr_u8.astype(np.float32)
    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    pixel_std = float(np.std(gray))
    include_overlays = bool(context.get("include_overlays", False))

    if pixel_std < 3.5 or min(rgb_img.size) < 24:
        cv_out = extract_opencv_forensics(
            arr_u8,
            pixel_std=pixel_std,
            generate_overlays=include_overlays,
        )
        base_metrics = {
            "pixel_std": round(pixel_std, 3),
            **cv_out["metrics"],
        }
        context["vision_metrics"] = base_metrics
        context["forensics"] = {
            "opencv_available": cv_out["opencv_available"],
            "opencv_version": cv_out["opencv_version"],
            "metrics": base_metrics,
            "opencv_signals": [],
            "overlays": cv_out["overlays"],
        }
        return {
            "status": "completed",
            "signals": [
                _make_signal(
                    "vision.insufficient_visual_entropy",
                    "Low visual information / uniform frame",
                    "unverifiable",
                    0.78,
                    0.82,
                    f"Pixel std={pixel_std:.2f} or tiny dimensions ({rgb_img.size[0]}x{rgb_img.size[1]}) lack forensic texture.",
                )
            ],
            "detail": "Low visual entropy; visual forensics inconclusive.",
        }

    ela_ratio, ela_delta, ela_mean, ela_diff = _compute_ela_map_and_metrics(rgb_img)
    noise_mad, noise_jump = _compute_noise_metrics(gray)
    fft_z, fft_mag = _compute_fft_map_and_zscore(gray)

    has_fft_anomaly = fft_z >= 5.2
    has_ela_spike = ela_ratio >= 2.25 and ela_delta >= 4.5
    has_noise_jump = noise_jump >= 3.2 and noise_mad >= 0.8

    cv_out = extract_opencv_forensics(
        arr_u8,
        ela_diff=ela_diff,
        fft_mag=fft_mag,
        pixel_std=pixel_std,
        has_fft_anomaly=has_fft_anomaly,
        has_ela_spike=has_ela_spike,
        has_noise_jump=has_noise_jump,
        generate_overlays=include_overlays,
    )

    combined_metrics = {
        "pixel_std": round(pixel_std, 3),
        "ela_outlier_ratio": round(ela_ratio, 3),
        "ela_delta_peak": round(ela_delta, 3),
        "ela_mean": round(ela_mean, 3),
        "noise_mad": round(noise_mad, 3),
        "noise_jump_ratio": round(noise_jump, 3),
        "fft_peak_zscore": round(fft_z, 3),
        **cv_out["metrics"],
    }
    context["vision_metrics"] = combined_metrics
    context["forensics"] = {
        "opencv_available": cv_out["opencv_available"],
        "opencv_version": cv_out["opencv_version"],
        "metrics": combined_metrics,
        "opencv_signals": cv_out["signals"],
        "overlays": cv_out["overlays"],
    }

    signals: list[dict[str, Any]] = []

    # 1. Spectral periodic grid / checkerboard artifacts (common in diffusion/GAN upsamplers)
    if has_fft_anomaly:
        fft_score = min(0.96, 0.70 + 0.05 * (fft_z - 5.2))
        signals.append(
            _make_signal(
                "vision.fft_spectral_anomaly",
                "Periodic 2D FFT spectral peaks",
                "synthetic",
                fft_score,
                0.90,
                f"Off-axis high-frequency spectral spikes (z={fft_z:.2f}) indicate synthetic upsampling or periodic patterns.",
            )
        )

    # 2. Localized splicing / recompression discontinuity via ELA
    if has_ela_spike:
        severity = min(0.96, 0.68 + 0.08 * (ela_ratio - 2.0))
        signals.append(
            _make_signal(
                "vision.ela_localized_spike",
                "Localized ELA compression spike",
                "manipulated",
                severity,
                0.94,
                f"Block ELA outlier ratio {ela_ratio:.2f}x (delta {ela_delta:.1f}) suggests localized splice or edit.",
            )
        )
    elif ela_ratio <= 1.55 and ela_delta < 3.8 and noise_mad >= 1.2 and not has_fft_anomaly:
        signals.append(
            _make_signal(
                "vision.ela_uniformity",
                "Uniform recompression residual",
                "authentic",
                0.76,
                0.78,
                f"Consistent JPEG error profile across spatial blocks (ratio {ela_ratio:.2f}x).",
            )
        )

    # 3. Sensor noise floor vs over-smoothed synthetic textures vs localized noise inconsistency
    if has_noise_jump:
        signals.append(
            _make_signal(
                "vision.noise_inconsistency",
                "Spatial sensor noise discontinuity",
                "manipulated",
                min(0.91, 0.64 + 0.06 * (noise_jump - 3.0)),
                0.84,
                f"Regional high-pass noise jump ({noise_jump:.2f}x) suggests composited or retouched region.",
            )
        )
    elif noise_mad < 1.05 and pixel_std >= 16.0:
        signals.append(
            _make_signal(
                "vision.over_smoothed_synthesis",
                "Suppressed camera sensor noise floor",
                "synthetic",
                0.80,
                0.82,
                f"Unusually smooth high-pass noise floor (MAD={noise_mad:.2f}) despite rich contrast (std={pixel_std:.1f}).",
            )
        )
    elif 1.3 <= noise_mad <= 16.0 and noise_jump < 2.6 and not has_fft_anomaly and not has_ela_spike:
        signals.append(
            _make_signal(
                "vision.sensor_noise_natural",
                "Natural sensor noise profile",
                "authentic",
                0.78,
                0.80,
                f"Consistent camera-like high-pass noise floor (MAD={noise_mad:.2f}, jump={noise_jump:.2f}x).",
            )
        )

    # 4. Append structured OpenCV forensic signals (Laplacian, Canny, YCrCb/HSV)
    signals.extend(cv_out["signals"])

    if not signals:
        signals.append(
            _make_signal(
                "vision.borderline_forensics",
                "Ambiguous visual forensic signature",
                "unverifiable",
                0.52,
                0.55,
                f"Metrics fell in borderline zone (ELA={ela_ratio:.2f}x, MAD={noise_mad:.2f}, FFT_z={fft_z:.2f}).",
            )
        )

    return {
        "status": "completed",
        "signals": signals,
        "detail": (
            f"ELA={ela_ratio:.2f}x, noise_MAD={noise_mad:.2f}, "
            f"FFT_z={fft_z:.2f}, LapVar={combined_metrics.get('laplacian_variance', 0)}, "
            f"Canny={combined_metrics.get('canny_edge_density', 0):.3f}"
        ),
    }
