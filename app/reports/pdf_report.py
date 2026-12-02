"""Zero-dependency Forensic Verification Certificate PDF 1.4 generator.

Produces a standards-compliant multi-page PDF binary (`%PDF-1.4` ... `%%EOF`)
using Standard 14 Type1 fonts (Helvetica, Helvetica-Bold, Courier) and vector
layout primitives so PDF export works offline on any OS or AWS EC2 Linux server.
"""

from __future__ import annotations

import textwrap
from typing import Any


PAGE_W = 612.0
PAGE_H = 792.0
MARGIN_X = 42.0
CONTENT_W = PAGE_W - 2 * MARGIN_X

VERDICT_COLORS = {
    "Authentic": (0.04, 0.45, 0.31),
    "Manipulated": (0.72, 0.28, 0.05),
    "Synthetic": (0.39, 0.16, 0.68),
    "Unverifiable": (0.25, 0.33, 0.43),
}


def _to_pdf_ascii(value: Any) -> str:
    """Normalize text to clean ASCII and escape PDF string delimiters."""
    raw = str(value if value is not None else "")
    replacements = {
        "\u2192": "->",
        "\u2194": "<->",
        "\u2014": "--",
        "\u2013": "-",
        "\u2026": "...",
        "\u00b7": "|",
        "\u00d7": "x",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
    for src, dst in replacements.items():
        raw = raw.replace(src, dst)
    cleaned = raw.encode("ascii", errors="replace").decode("ascii")
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _PdfDocBuilder:
    """Incremental PDF 1.4 vector + text stream builder with automatic page breaks."""

    def __init__(self) -> None:
        self.pages: list[list[str]] = [[]]
        self.y = PAGE_H - 42.0

    @property
    def cur(self) -> list[str]:
        return self.pages[-1]

    def new_page(self) -> None:
        self.pages.append([])
        self.y = PAGE_H - 48.0
        self.text(MARGIN_X, PAGE_H - 28.0, "SIGNALLENS FORENSIC CERTIFICATE (CONT.)", font="F2", size=8.5, rgb=(0.40, 0.46, 0.54))
        self.line(MARGIN_X, PAGE_H - 34.0, PAGE_W - MARGIN_X, PAGE_H - 34.0, rgb=(0.80, 0.84, 0.90), width=0.6)

    def ensure_space(self, needed_pt: float) -> None:
        if self.y - needed_pt < 54.0:
            self.new_page()

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill_rgb: tuple[float, float, float] | None = None,
        stroke_rgb: tuple[float, float, float] | None = None,
        line_w: float = 0.75,
    ) -> None:
        ops: list[str] = ["q"]
        if fill_rgb is not None:
            ops.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg")
        if stroke_rgb is not None:
            ops.append(f"{line_w:.2f} w")
            ops.append(f"{stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG")
        ops.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re")
        if fill_rgb is not None and stroke_rgb is not None:
            ops.append("B")
        elif fill_rgb is not None:
            ops.append("f")
        elif stroke_rgb is not None:
            ops.append("S")
        ops.append("Q")
        self.cur.append(" ".join(ops))

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        rgb: tuple[float, float, float] = (0.78, 0.82, 0.88),
        width: float = 0.75,
    ) -> None:
        self.cur.append(
            f"q {width:.2f} w {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG "
            f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S Q"
        )

    def text(
        self,
        x: float,
        y: float,
        content: str,
        *,
        font: str = "F1",
        size: float = 9.5,
        rgb: tuple[float, float, float] = (0.10, 0.13, 0.18),
    ) -> None:
        esc = _to_pdf_ascii(content)
        self.cur.append(
            f"BT /{font} {size:.1f} Tf {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg "
            f"{x:.2f} {y:.2f} Td ({esc}) Tj ET"
        )

    def section_heading(self, title: str) -> None:
        self.ensure_space(28.0)
        self.y -= 8.0
        self.text(MARGIN_X, self.y, title.upper(), font="F2", size=10.0, rgb=(0.11, 0.25, 0.56))
        self.y -= 5.0
        self.line(MARGIN_X, self.y, PAGE_W - MARGIN_X, self.y, rgb=(0.75, 0.81, 0.90), width=0.8)
        self.y -= 13.0

    def wrapped_lines(
        self,
        content: str,
        *,
        x: float = MARGIN_X,
        width_chars: int = 92,
        font: str = "F1",
        size: float = 9.2,
        line_h: float = 12.5,
        rgb: tuple[float, float, float] = (0.14, 0.18, 0.24),
    ) -> None:
        lines = textwrap.wrap(str(content or "-"), width=width_chars) or ["-"]
        for ln in lines:
            self.ensure_space(line_h + 4.0)
            self.text(x, self.y, ln, font=font, size=size, rgb=rgb)
            self.y -= line_h

    def compile(self) -> bytes:
        """Assemble valid PDF 1.4 bytes with exact xref byte offsets."""
        # Object numbering:
        # 1 = Catalog, 2 = Pages, 3 = F1 (Helvetica), 4 = F2 (Helvetica-Bold), 5 = F3 (Courier)
        # Then per page i: (6 + 2*i) = Page object, (7 + 2*i) = Content stream
        objects: dict[int, bytes] = {}
        page_ids: list[int] = []

        for idx, ops in enumerate(self.pages):
            page_id = 6 + 2 * idx
            content_id = 7 + 2 * idx
            page_ids.append(page_id)

            footer_op = (
                f"BT /F1 8.0 Tf 0.45 0.50 0.58 rg {MARGIN_X:.2f} 26.00 Td "
                f"({_to_pdf_ascii(f'SignalLens Forensic Verification Certificate | Page {idx + 1} of {len(self.pages)}')}) Tj ET"
            )
            stream_data = ("\n".join(ops + [footer_op]) + "\n").encode("latin-1", errors="replace")
            objects[content_id] = (
                f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
                + stream_data
                + b"endstream"
            )
            objects[page_id] = (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W:.0f} {PAGE_H:.0f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")

        kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[2] = f"<< /Type /Pages /Kids [ {kids_str} ] /Count {len(page_ids)} >>".encode("ascii")
        objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
        objects[4] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"
        objects[5] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"

        max_obj = max(objects.keys())
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: dict[int, int] = {}

        for obj_id in range(1, max_obj + 1):
            offsets[obj_id] = len(out)
            out.extend(f"{obj_id} 0 obj\n".encode("ascii"))
            out.extend(objects[obj_id])
            out.extend(b"\nendobj\n")

        xref_offset = len(out)
        out.extend(f"xref\n0 {max_obj + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for obj_id in range(1, max_obj + 1):
            out.extend(f"{offsets[obj_id]:010d} 00000 n \n".encode("ascii"))

        out.extend(
            f"trailer\n<< /Size {max_obj + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
        )
        return bytes(out)


def _derive_provenance_status(submission: dict[str, Any]) -> str:
    """Summarize metadata & claim provenance status for the certificate."""
    signals = submission.get("top_signals") or []
    keys = {s.get("signal_key", "") for s in signals}
    if "meta.ai_generator_marker" in keys:
        return "Synthetic AI Generation Marker Detected in Container Metadata"
    if "meta.editor_software" in keys:
        return "Post-Processing Editor Software Tag Detected (EXIF/Info)"
    if "meta.exif_camera_present" in keys:
        return "Camera EXIF Provenance Present & Consistent"
    if "meta.exif_stripped" in keys:
        return "Camera EXIF Stripped / Absent (Unattributed Container)"
    if submission.get("media_type") == "text":
        return "Text-Only Claim Submission (No Image Container Supplied)"
    return "Standard Container Parsed (No Explicit Camera/Editor Tag)"


def generate_forensic_pdf(submission: dict[str, Any]) -> bytes:
    """Render an official SignalLens Forensic Verification Certificate PDF."""
    doc = _PdfDocBuilder()

    verdict = str(submission.get("verdict", "Unverifiable"))
    uid = str(submission.get("submission_uid", "unknown"))
    sha256 = str(submission.get("sha256_hash", "-"))
    filename = str(submission.get("filename", "-"))
    media_type = str(submission.get("media_type", "multimodal"))
    confidence = float(submission.get("confidence", 0.0))
    uncertainty = float(submission.get("uncertainty", 0.0))
    cache_hit = bool(submission.get("cache_hit", False))
    cache_lookup_ms = float(submission.get("cache_lookup_ms", 0.0))
    processing_ms = float(submission.get("processing_ms", 0.0))
    created_at = str(submission.get("created_at", "-"))
    claim_text = str(submission.get("claim_text", "") or "(No claim text provided)")
    summary = str(submission.get("summary", ""))

    # Header Banner
    banner_h = 58.0
    doc.rect(MARGIN_X, PAGE_H - 42.0 - banner_h, CONTENT_W, banner_h, fill_rgb=(0.08, 0.13, 0.22))
    doc.text(MARGIN_X + 14.0, PAGE_H - 64.0, "SIGNALLENS - FORENSIC VERIFICATION CERTIFICATE", font="F2", size=13.5, rgb=(1.0, 1.0, 1.0))
    doc.text(
        MARGIN_X + 14.0,
        PAGE_H - 82.0,
        f"Case UID: {uid}   |   Issued: {created_at}   |   Modality: {media_type}",
        font="F1",
        size=8.8,
        rgb=(0.82, 0.88, 0.96),
    )
    doc.y = PAGE_H - 42.0 - banner_h - 14.0

    # Verdict Callout Box
    v_rgb = VERDICT_COLORS.get(verdict, (0.25, 0.33, 0.43))
    box_h = 54.0
    doc.rect(
        MARGIN_X,
        doc.y - box_h,
        CONTENT_W,
        box_h,
        fill_rgb=(0.96, 0.97, 0.99),
        stroke_rgb=v_rgb,
        line_w=1.4,
    )
    doc.text(MARGIN_X + 12.0, doc.y - 18.0, f"FINAL VERDICT: {verdict.upper()}", font="F2", size=12.5, rgb=v_rgb)
    doc.text(
        MARGIN_X + 12.0,
        doc.y - 34.0,
        f"Confidence: {confidence:.1%}    |    Uncertainty Score: {uncertainty:.1%}    |    "
        f"Latency: {processing_ms:.2f} ms    |    Cache: {'HIT' if cache_hit else 'MISS'} ({cache_lookup_ms:.3f} ms)",
        font="F1",
        size=9.0,
        rgb=(0.15, 0.19, 0.25),
    )
    doc.text(
        MARGIN_X + 12.0,
        doc.y - 47.0,
        f"SHA-256 Digest: {sha256}",
        font="F3",
        size=7.6,
        rgb=(0.25, 0.30, 0.38),
    )
    doc.y -= box_h + 10.0

    # 1. Case Provenance & Narrative Summary
    doc.section_heading("1. Provenance Status & Forensic Technical Summary")
    provenance = _derive_provenance_status(submission)
    doc.wrapped_lines(f"Artifact Filename: {filename}", font="F2", size=9.2)
    doc.wrapped_lines(f"Provenance Status: {provenance}", font="F1", size=9.2)
    doc.wrapped_lines(f"Submitted Claim: {claim_text}", font="F1", size=9.0)
    doc.y -= 3.0
    doc.wrapped_lines(f"Technical Summary: {summary}", font="F1", size=9.0)

    # 2. OpenCV & Vision Forensic Metrics
    doc.section_heading("2. OpenCV & Vision Forensic Telemetry")
    forensics = submission.get("forensics") or {}
    metrics = forensics.get("metrics") or {}
    cv_status = (
        f"OpenCV v{forensics.get('opencv_version', '?')}"
        if forensics.get("opencv_available")
        else "NumPy Fallback"
    )
    doc.wrapped_lines(f"Vision Engine: {cv_status}", font="F2", size=9.0)

    if metrics:
        rows = [
            ("Laplacian Variance", f"{metrics.get('laplacian_variance', '-')}", "Laplacian Block Jump", f"{metrics.get('laplacian_block_jump', '-')}x"),
            ("Canny Seam Density", f"{metrics.get('canny_edge_density', '-')}", "Canny Cluster Jump", f"{metrics.get('canny_block_jump', '-')}x"),
            ("ELA Outlier Ratio", f"{metrics.get('ela_outlier_ratio', '-')}x", "ELA Delta Peak", f"{metrics.get('ela_delta_peak', '-')}"),
            ("2D FFT Peak Z-Score", f"{metrics.get('fft_peak_zscore', '-')}", "Noise Floor MAD", f"{metrics.get('noise_mad', '-')}"),
            ("YCrCb Chroma/Luma", f"{metrics.get('chroma_luma_ratio', '-')}", "HSV Saturation Mean", f"{metrics.get('hsv_saturation_mean', '-')}"),
        ]
        for l1, v1, l2, v2 in rows:
            doc.ensure_space(16.0)
            doc.text(MARGIN_X + 4.0, doc.y, f"{l1}:", font="F2", size=8.8)
            doc.text(MARGIN_X + 135.0, doc.y, str(v1), font="F3", size=8.8)
            doc.text(MARGIN_X + 268.0, doc.y, f"{l2}:", font="F2", size=8.8)
            doc.text(MARGIN_X + 402.0, doc.y, str(v2), font="F3", size=8.8)
            doc.y -= 13.5
    else:
        doc.wrapped_lines("No pixel-level vision metrics recorded (text-only or legacy seed submission).", size=8.8)

    # 3. DSA Pipeline Queue & SignalGraph Consensus
    doc.section_heading("3. DSA Pipeline Queue & Cross-Modality SignalGraph")
    for st in submission.get("stage_trace") or []:
        line_str = (
            f"Stage {st.get('queue_position', '-')}: {st.get('stage', '-')} "
            f"[{st.get('status', '-')}] - {st.get('duration_ms', 0)} ms, "
            f"{st.get('signal_count', 0)} signal(s). {st.get('detail', '')}"
        )
        doc.wrapped_lines(line_str, width_chars=96, size=8.7, line_h=11.5)

    g = submission.get("graph_summary") or {}
    doc.y -= 2.0
    doc.wrapped_lines(
        f"SignalGraph Adjacency Summary: {g.get('node_count', 0)} nodes, "
        f"{g.get('edge_count', 0)} edges ({g.get('support_count', 0)} support, "
        f"{g.get('conflict_count', 0)} conflict(s), conflict_ratio={g.get('conflict_ratio', 0)}).",
        font="F2",
        size=8.8,
    )
    for c in g.get("conflicts") or []:
        doc.wrapped_lines(
            f"  [CONFLICT weight={c.get('weight', 0)}] {c.get('source')} -> {c.get('target')}: {c.get('rationale', '')}",
            font="F3",
            size=8.2,
            line_h=11.0,
            rgb=(0.62, 0.16, 0.08),
        )

    # 4. Top Max-Heap Ranked Signals
    doc.section_heading("4. Top Contributing Signals (SignalMaxHeap Priority Order)")
    signals = submission.get("top_signals") or []
    if not signals:
        doc.wrapped_lines("No signals recorded.", size=9.0)
    else:
        for sig in signals:
            header = (
                f"#{sig.get('rank_order', '-')} [{sig.get('modality', '-')}/{sig.get('polarity', '-')}] "
                f"{sig.get('label', '-')} | contrib={sig.get('contribution', 0):.4f} "
                f"(score={sig.get('score', 0):.2f} x weight={sig.get('weight', 0):.2f})"
            )
            doc.wrapped_lines(header, font="F2", size=8.7, line_h=11.5)
            doc.wrapped_lines(f"   {sig.get('detail', '')}", font="F1", size=8.4, line_h=11.0, rgb=(0.25, 0.30, 0.38))

    return doc.compile()
