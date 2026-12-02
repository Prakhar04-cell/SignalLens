"""OpenCV forensic signal extractor and visual overlay generator.

Extracts structured computer-vision forensic features using `opencv-python-headless`:
  1. Laplacian sharpness/focus variance & spatial block variance jump
  2. Canny edge density & spatial boundary clustering anomaly
  3. YCrCb / HSV color-space chrominance-to-luminance residual & saturation checks
  4. Compact forensic preview overlays (Original, ELA Heatmap, Canny Edges, Anomaly Composite)

Falls back cleanly if `cv2` is unavailable in minimal environments.
"""

from __future__ import annotations

import base64
import io
from typing import Any

import numpy as np
from PIL import Image

try:
    import cv2

    HAS_OPENCV = True
    OPENCV_VERSION = str(cv2.__version__)
except Exception:  # pragma: no cover - defensive fallback
    cv2 = None  # type: ignore[assignment]
    HAS_OPENCV = False
    OPENCV_VERSION = "unavailable"


def _make_cv_signal(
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


def _block_stats(map_2d: np.ndarray, grid: int = 6, use_var: bool = False) -> tuple[float, float, float]:
    """Compute (median, p95, max) over a grid of spatial blocks."""
    h, w = map_2d.shape
    rows = max(2, min(grid, h // 8))
    cols = max(2, min(grid, w // 8))
    bh = max(1, h // rows)
    bw = max(1, w // cols)
    vals: list[float] = []
    for r in range(rows):
        for c in range(cols):
            patch = map_2d[r * bh : (r + 1) * bh, c * bw : (c + 1) * bw]
            if patch.size > 0:
                vals.append(float(np.var(patch)) if use_var else float(np.mean(patch)))
    if not vals:
        return 0.0, 0.0, 0.0
    arr = np.asarray(vals, dtype=np.float64)
    return float(np.median(arr)), float(np.percentile(arr, 95)), float(np.max(arr))


def _encode_rgb_data_url(rgb: np.ndarray, *, max_side: int = 320, quality: int = 84) -> str:
    """Encode an RGB uint8 NumPy array into a compact JPEG base64 data URL."""
    h, w = rgb.shape[:2]
    if max(h, w) > max_side:
        scale = max_side / float(max(h, w))
        nh = max(1, int(round(h * scale)))
        nw = max(1, int(round(w * scale)))
        if HAS_OPENCV:
            rgb = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
        else:
            rgb = np.asarray(Image.fromarray(rgb).resize((nw, nh), Image.Resampling.BILINEAR))

    if HAS_OPENCV:
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if ok:
            b64 = base64.b64encode(buf.tobytes()).decode("ascii")
            return f"data:image/jpeg;base64,{b64}"

    pil_buf = io.BytesIO()
    Image.fromarray(rgb, mode="RGB").save(pil_buf, format="JPEG", quality=quality)
    b64 = base64.b64encode(pil_buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _build_overlays(
    rgb_u8: np.ndarray,
    ela_diff: np.ndarray | None,
    edges: np.ndarray | None,
    lap_abs: np.ndarray | None,
    fft_mag: np.ndarray | None = None,
) -> dict[str, str]:
    """Generate visual forensic preview overlays as base64 data URLs."""
    h, w = rgb_u8.shape[:2]
    overlays: dict[str, str] = {
        "original_data_url": _encode_rgb_data_url(rgb_u8),
    }

    # 1. ELA Heatmap
    if ela_diff is not None:
        ela_scaled = np.clip(ela_diff * 12.0, 0, 255).astype(np.uint8)
        if HAS_OPENCV:
            ela_bgr = cv2.applyColorMap(ela_scaled, cv2.COLORMAP_INFERNO)
            ela_rgb = cv2.cvtColor(ela_bgr, cv2.COLOR_BGR2RGB)
        else:
            ela_rgb = np.stack([ela_scaled, (ela_scaled * 0.5).astype(np.uint8), 255 - ela_scaled], axis=-1)
        overlays["ela_heatmap_data_url"] = _encode_rgb_data_url(ela_rgb)

    # 2. Laplacian / Canny Edge Forensics Visualization
    if edges is not None or lap_abs is not None:
        edge_rgb = (rgb_u8.astype(np.float32) * 0.22).astype(np.uint8)
        if lap_abs is not None:
            p98 = float(np.percentile(lap_abs, 98)) if lap_abs.size else 1.0
            lap_glow = np.clip((lap_abs / max(1.0, p98)) * 180.0, 0.0, 180.0).astype(np.uint8)
            edge_rgb[:, :, 0] = np.clip(edge_rgb[:, :, 0].astype(np.int32) + (lap_glow // 3), 0, 255).astype(np.uint8)
            edge_rgb[:, :, 1] = np.clip(edge_rgb[:, :, 1].astype(np.int32) + (lap_glow // 2), 0, 255).astype(np.uint8)
            edge_rgb[:, :, 2] = np.clip(edge_rgb[:, :, 2].astype(np.int32) + lap_glow, 0, 255).astype(np.uint8)
        if edges is not None:
            mask = edges > 0
            edge_rgb[mask] = np.array([56, 232, 255], dtype=np.uint8)
        overlays["canny_edges_data_url"] = _encode_rgb_data_url(edge_rgb)

    # 3. 2D FFT Spectral Magnitude Visualization
    if fft_mag is not None and fft_mag.size > 0:
        f_min = float(np.min(fft_mag))
        f_max = float(np.max(fft_mag))
        norm = (fft_mag - f_min) / max(1e-6, f_max - f_min)
        fft_u8 = np.clip(norm * 255.0, 0, 255).astype(np.uint8)
        if HAS_OPENCV:
            cmap = getattr(cv2, "COLORMAP_MAGMA", cv2.COLORMAP_INFERNO)
            fft_bgr = cv2.applyColorMap(fft_u8, cmap)
            fft_rgb = cv2.cvtColor(fft_bgr, cv2.COLOR_BGR2RGB)
        else:
            fft_rgb = np.stack([fft_u8, (fft_u8 * 0.45).astype(np.uint8), 255 - (fft_u8 // 2)], axis=-1)
        overlays["fft_spectrum_data_url"] = _encode_rgb_data_url(fft_rgb)

    # 4. Composite Anomaly Overlay (ELA + high-pass residual blended onto original)
    if ela_diff is not None or lap_abs is not None:
        heat_norm = np.zeros((h, w), dtype=np.float32)
        if ela_diff is not None:
            ela_cap = np.clip(ela_diff * 14.0, 0.0, 255.0)
            heat_norm = np.maximum(heat_norm, ela_cap)
        if lap_abs is not None:
            p99 = float(np.percentile(lap_abs, 99)) if lap_abs.size else 1.0
            lap_scaled = np.clip((lap_abs / max(1.0, p99)) * 210.0, 0.0, 255.0)
            heat_norm = 0.65 * heat_norm + 0.35 * lap_scaled

        heat_u8 = np.clip(heat_norm, 0, 255).astype(np.uint8)
        if HAS_OPENCV:
            heat_bgr = cv2.applyColorMap(heat_u8, cv2.COLORMAP_TURBO)
            heat_rgb = cv2.cvtColor(heat_bgr, cv2.COLOR_BGR2RGB)
            blended = cv2.addWeighted(rgb_u8, 0.52, heat_rgb, 0.48, 0)
        else:
            heat_rgb = np.stack([heat_u8, np.zeros_like(heat_u8), 255 - heat_u8], axis=-1)
            blended = np.clip(0.55 * rgb_u8 + 0.45 * heat_rgb, 0, 255).astype(np.uint8)
        overlays["anomaly_overlay_data_url"] = _encode_rgb_data_url(blended)

    return overlays


def extract_opencv_forensics(
    rgb_u8: np.ndarray,
    *,
    ela_diff: np.ndarray | None = None,
    fft_mag: np.ndarray | None = None,
    pixel_std: float = 0.0,
    has_fft_anomaly: bool = False,
    has_ela_spike: bool = False,
    has_noise_jump: bool = False,
    generate_overlays: bool = False,
) -> dict[str, Any]:
    """Run OpenCV Laplacian, Canny, and YCrCb/HSV chrominance forensic checks.

    Returns `{ "opencv_available", "opencv_version", "metrics", "signals", "overlays" }`.
    """
    h, w = rgb_u8.shape[:2]
    if not HAS_OPENCV:
        overlays = (
            _build_overlays(rgb_u8, ela_diff, None, None, fft_mag) if generate_overlays else {}
        )
        return {
            "opencv_available": False,
            "opencv_version": "unavailable",
            "metrics": {"image_width": int(w), "image_height": int(h)},
            "signals": [],
            "overlays": overlays,
        }

    gray = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2GRAY)

    # 1. Laplacian sharpness/blur variance & block variance jump
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    lap_abs = np.abs(lap)
    laplacian_var = float(lap.var())
    lap_med_b, lap_p95_b, _ = _block_stats(lap, grid=6, use_var=True)
    lap_block_jump = (lap_p95_b + 1.0) / (lap_med_b + 1.0)

    # 2. Canny edge density & spatial boundary clustering
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    edges = cv2.Canny(blurred, 60, 180)
    edge_bin = (edges > 0).astype(np.float32)
    canny_edge_density = float(edge_bin.mean())
    edge_med_b, edge_p95_b, edge_max_b = _block_stats(edge_bin, grid=6, use_var=False)
    canny_block_jump = (edge_p95_b + 0.01) / (edge_med_b + 0.01)
    canny_block_delta = edge_max_b - edge_med_b

    # 3. Color-space YCrCb & HSV chrominance anomalies
    ycrcb = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2YCrCb)
    hsv = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2HSV)

    y_lap = np.abs(cv2.Laplacian(ycrcb[:, :, 0], cv2.CV_64F))
    cr_lap = np.abs(cv2.Laplacian(ycrcb[:, :, 1], cv2.CV_64F))
    cb_lap = np.abs(cv2.Laplacian(ycrcb[:, :, 2], cv2.CV_64F))
    chroma_lap = 0.5 * (cr_lap + cb_lap)

    y_lap_mad = float(np.median(y_lap))
    chroma_lap_mad = float(np.median(chroma_lap))
    chroma_luma_ratio = chroma_lap_mad / max(0.25, y_lap_mad)

    ch_med_b, ch_p95_b, ch_max_b = _block_stats(chroma_lap, grid=6, use_var=False)
    chroma_block_jump = (ch_p95_b + 0.1) / (ch_med_b + 0.1)
    chroma_block_delta = ch_max_b - ch_med_b

    hsv_sat_mean = float(hsv[:, :, 1].mean())
    hsv_sat_std = float(hsv[:, :, 1].std())

    metrics = {
        "image_width": int(w),
        "image_height": int(h),
        "laplacian_variance": round(laplacian_var, 2),
        "laplacian_block_jump": round(lap_block_jump, 3),
        "canny_edge_density": round(canny_edge_density, 4),
        "canny_block_jump": round(canny_block_jump, 3),
        "canny_block_delta": round(canny_block_delta, 4),
        "chroma_luma_ratio": round(chroma_luma_ratio, 3),
        "chroma_block_jump": round(chroma_block_jump, 3),
        "hsv_saturation_mean": round(hsv_sat_mean, 2),
        "hsv_saturation_std": round(hsv_sat_std, 2),
    }

    overlays = (
        _build_overlays(rgb_u8, ela_diff, edges, lap_abs, fft_mag)
        if generate_overlays
        else {}
    )

    signals: list[dict[str, Any]] = []
    if pixel_std < 3.5 or min(h, w) < 24:
        return {
            "opencv_available": True,
            "opencv_version": OPENCV_VERSION,
            "metrics": metrics,
            "signals": signals,
            "overlays": overlays,
        }

    # --- Emit structured OpenCV forensic signals ---
    # A. Laplacian sharpness / focus / splice variance jump
    if lap_block_jump >= 5.5 and laplacian_var >= 25.0:
        signals.append(
            _make_cv_signal(
                "vision.cv_laplacian_splice_jump",
                "OpenCV Laplacian sharpness jump",
                "manipulated",
                min(0.92, 0.65 + 0.025 * (lap_block_jump - 5.5)),
                0.78,
                f"Block Laplacian variance jump {lap_block_jump:.2f}x (var={laplacian_var:.1f}) indicates spliced focus discontinuity.",
            )
        )
    elif laplacian_var < 18.0 and pixel_std >= 16.0:
        signals.append(
            _make_cv_signal(
                "vision.cv_laplacian_oversmooth",
                "OpenCV low Laplacian sharpness variance",
                "synthetic",
                0.78,
                0.76,
                f"Global Laplacian variance ({laplacian_var:.1f}) is abnormally low for high-contrast content (std={pixel_std:.1f}).",
            )
        )
    elif (
        20.0 <= laplacian_var <= 3500.0
        and lap_block_jump < 5.0
        and not has_fft_anomaly
        and not has_ela_spike
        and not has_noise_jump
    ):
        signals.append(
            _make_cv_signal(
                "vision.cv_laplacian_focus_natural",
                "OpenCV consistent Laplacian sharpness",
                "authentic",
                0.72,
                0.62,
                f"Uniform optical focus variance across blocks (var={laplacian_var:.1f}, jump={lap_block_jump:.2f}x).",
            )
        )

    # B. Canny edge density & boundary clustering
    if canny_block_jump >= 3.0 and canny_block_delta >= 0.12:
        signals.append(
            _make_cv_signal(
                "vision.cv_canny_boundary_anomaly",
                "OpenCV Canny edge cluster anomaly",
                "manipulated",
                min(0.90, 0.66 + 0.05 * (canny_block_jump - 3.0)),
                0.78,
                f"Localized Canny edge clustering ({canny_block_jump:.2f}x, delta={canny_block_delta:.2f}) aligns with pasted boundary/patch.",
            )
        )
    elif (
        (canny_edge_density > 0.28 and canny_block_jump < 1.8 and not has_ela_spike)
        or (
            canny_edge_density < 0.004
            and pixel_std >= 16.0
            and (laplacian_var < 20.0 or has_fft_anomaly)
        )
    ):
        signals.append(
            _make_cv_signal(
                "vision.cv_canny_edge_anomaly",
                "OpenCV Canny edge distribution anomaly",
                "synthetic",
                0.72,
                0.70,
                f"Canny edge density ({canny_edge_density:.3f}, jump={canny_block_jump:.2f}x) reflects synthetic smoothing or periodic lattice.",
            )
        )
    elif (
        0.0005 <= canny_edge_density <= 0.25
        and canny_block_jump < 2.8
        and not has_fft_anomaly
        and not has_ela_spike
        and not has_noise_jump
    ):
        signals.append(
            _make_cv_signal(
                "vision.cv_canny_edge_natural",
                "OpenCV natural Canny edge balance",
                "authentic",
                0.70,
                0.58,
                f"Balanced spatial Canny edge density ({canny_edge_density:.3f}, jump={canny_block_jump:.2f}x).",
            )
        )

    # C. Color-space YCrCb / HSV chrominance forensics
    if chroma_block_jump >= 3.2 and chroma_block_delta >= 1.5:
        signals.append(
            _make_cv_signal(
                "vision.cv_chrominance_splice",
                "OpenCV YCrCb chrominance discontinuity",
                "manipulated",
                min(0.90, 0.65 + 0.05 * (chroma_block_jump - 3.2)),
                0.76,
                f"Spatial Cr/Cb residual jump ({chroma_block_jump:.2f}x) suggests foreign color/compression patch.",
            )
        )
    elif (chroma_luma_ratio < 0.08 and pixel_std >= 16.0) or (
        hsv_sat_mean > 155.0 and chroma_lap_mad < 1.5
    ):
        signals.append(
            _make_cv_signal(
                "vision.cv_chrominance_synthesis",
                "OpenCV YCrCb/HSV chrominance anomaly",
                "synthetic",
                0.74,
                0.68,
                f"Chroma/luma residual ratio ({chroma_luma_ratio:.2f}) and HSV saturation ({hsv_sat_mean:.1f}) deviate from camera Bayer noise.",
            )
        )
    elif (
        0.09 <= chroma_luma_ratio <= 1.35
        and chroma_block_jump < 2.8
        and not has_fft_anomaly
        and not has_ela_spike
        and not has_noise_jump
    ):
        signals.append(
            _make_cv_signal(
                "vision.cv_chrominance_natural",
                "OpenCV natural YCrCb chrominance",
                "authentic",
                0.70,
                0.56,
                f"Consistent YCrCb chrominance-to-luminance noise ratio ({chroma_luma_ratio:.2f}).",
            )
        )

    return {
        "opencv_available": True,
        "opencv_version": OPENCV_VERSION,
        "metrics": metrics,
        "signals": signals,
        "overlays": overlays,
    }
