"""End-to-end Multimodal Authenticity Pipeline integrating all 4 DSA components.

Pipeline execution flow:
  1. SHA256HashCache (Hash Map): O(1) deduplication lookup by content+claim SHA-256
  2. AnalysisQueue (deque): FIFO staged execution (`metadata -> vision -> text`)
  3. SignalGraph (Adjacency List): Cross-modality conflict & support graph analysis
  4. SignalMaxHeap (heapq Max-Heap): Top-K signal prioritization by contribution
  5. Fusion Scorer + SQLite persistence (`submissions`, `signals`)
"""

from __future__ import annotations

import math
import time
import uuid
from pathlib import Path
from typing import Any

from app.analyzers.metadata_analyzer import analyze_metadata
from app.analyzers.text_analyzer import SemanticClaimIndex, analyze_text
from app.analyzers.vision_analyzer import analyze_vision
from app.config import settings
from app.db.database import find_submission_by_hash, save_submission, utc_now_iso
from app.dsa import (
    AnalysisQueue,
    SHA256HashCache,
    SignalGraph,
    SignalMaxHeap,
    StageTask,
    compute_sha256,
)


POLARITY_TO_VERDICT = {
    "authentic": "Authentic",
    "manipulated": "Manipulated",
    "synthetic": "Synthetic",
    "unverifiable": "Unverifiable",
}


class AuthenticityPipeline:
    """Coordinates DSA components, multimodal analyzers, fusion, and persistence."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        cache_capacity: int | None = None,
        top_k: int | None = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else settings.db_path
        self.top_k = top_k or settings.top_k_signals
        self.cache = SHA256HashCache(capacity=cache_capacity or settings.cache_capacity)
        self.claim_index = SemanticClaimIndex(db_path=self.db_path)

    def refresh_claim_index(self) -> None:
        """Reload SQLite reference claims into the semantic retriever."""
        self.claim_index.reload()

    def _fuse_verdict(
        self,
        signals: list[dict[str, Any]],
        graph_summary: dict[str, Any],
        has_media: bool,
        has_text: bool,
        context: dict[str, Any] | None = None,
    ) -> tuple[str, float, float, str]:
        """Combine weighted signals and graph conflict penalty into calibrated verdict."""
        if not signals:
            return (
                "Unverifiable",
                0.35,
                0.75,
                "No media or claim evidence was provided for verification.",
            )

        totals: dict[str, float] = {
            "authentic": 0.0,
            "manipulated": 0.0,
            "synthetic": 0.0,
            "unverifiable": 0.0,
        }
        for sig in signals:
            pol = sig.get("polarity", "unverifiable")
            if pol in totals:
                totals[pol] += float(sig.get("contribution", 0.0))

        # Core directional evidence (exclude unverifiable from primary class competition unless dominant)
        directional = {
            k: totals[k] for k in ("authentic", "manipulated", "synthetic")
        }
        sorted_dir = sorted(directional.items(), key=lambda kv: kv[1], reverse=True)
        best_pol, best_val = sorted_dir[0]
        second_pol, second_val = sorted_dir[1]

        total_dir = sum(directional.values())
        unverif_val = totals["unverifiable"]
        conflict_ratio = float(graph_summary.get("conflict_ratio", 0.0))
        conflict_count = int(graph_summary.get("conflict_count", 0))

        margin = best_val - second_val

        # Determine if evidence is genuinely insufficient or too conflicted
        # Note: a manipulative/synthetic signal that contradicts an authentic EXIF or raw-claim
        # assertion SHOULD still surface Manipulated/Synthetic if its forensic evidence is strong,
        # while raising the uncertainty score cleanly.
        if best_val < 0.42:
            verdict = "Unverifiable"
        elif not has_media and has_text and unverif_val >= best_val:
            verdict = "Unverifiable"
        elif best_val < 0.72 and unverif_val > best_val * 1.15:
            verdict = "Unverifiable"
        elif margin < 0.12 and conflict_ratio >= 0.45:
            verdict = "Unverifiable"
        else:
            verdict = POLARITY_TO_VERDICT[best_pol]

        # Calibrate confidence and uncertainty cleanly in [0, 1]
        if verdict == "Unverifiable":
            raw_conf = 0.36 + 0.22 * min(1.0, unverif_val / 1.2)
            confidence = max(0.30, min(0.62, raw_conf))
            uncertainty = max(0.48, min(0.92, 1.0 - confidence + 0.14 * conflict_ratio))
        else:
            strength = 1.0 - math.exp(-1.15 * best_val)
            dominance = best_val / max(1e-6, total_dir + 0.35 * unverif_val)
            raw_conf = 0.48 + 0.48 * (0.55 * strength + 0.45 * dominance) - 0.16 * conflict_ratio
            confidence = max(0.40, min(0.98, raw_conf))
            uncertainty = max(
                0.03,
                min(0.75, (1.0 - confidence) * 0.85 + 0.22 * conflict_ratio),
            )

        confidence = round(confidence, 4)
        uncertainty = round(uncertainty, 4)

        summary = self._build_summary(
            verdict=verdict,
            confidence=confidence,
            uncertainty=uncertainty,
            conflict_count=conflict_count,
            signals=signals,
            context=context or {},
        )
        return verdict, confidence, uncertainty, summary

    @staticmethod
    def _build_summary(
        verdict: str,
        confidence: float,
        uncertainty: float,
        conflict_count: int,
        signals: list[dict[str, Any]],
        context: dict[str, Any] | None = None,
    ) -> str:
        """Build a deterministic, forensics-grade multimodal technical narrative."""
        ctx = context or {}
        ranked = sorted(signals, key=lambda x: x["contribution"], reverse=True)
        top_labels = [s["label"] for s in ranked[:2]]
        cue_text = "; ".join(top_labels) if top_labels else "sparse evidence"

        meta_sigs = [s for s in ranked if s.get("modality") == "metadata"]
        vision_sigs = [s for s in ranked if s.get("modality") == "vision"]
        text_sigs = [s for s in ranked if s.get("modality") == "text"]

        # 1. Provenance clause
        img_meta = ctx.get("image_meta") or {}
        if meta_sigs:
            meta_clause = f"EXIF/Container ({img_meta.get('format', 'IMG')} {img_meta.get('width', '?')}x{img_meta.get('height', '?')}): {meta_sigs[0]['detail']}"
        else:
            meta_clause = "EXIF/Container: no image provenance supplied."

        # 2. Vision + OpenCV clause
        vm = ctx.get("vision_metrics") or {}
        if vm:
            vis_clause = (
                f"Vision/OpenCV: ELA ratio={vm.get('ela_outlier_ratio', 0):.2f}x (delta={vm.get('ela_delta_peak', 0):.1f}), "
                f"Laplacian var={vm.get('laplacian_variance', 0):.1f}, "
                f"Canny density={vm.get('canny_edge_density', 0):.3f}, "
                f"FFT z={vm.get('fft_peak_zscore', 0):.2f}."
            )
        elif vision_sigs:
            vis_clause = f"Vision: {vision_sigs[0]['detail']}"
        else:
            vis_clause = "Vision: skipped (text-only submission)."

        # 3. Text reference claim clause
        matches = ctx.get("claim_matches") or []
        if matches:
            top_m = matches[0]
            txt_clause = (
                f"Text/Claim ({ctx.get('text_backend', 'numpy-tfidf')}): nearest reference "
                f"{top_m['claim_uid']} [{top_m['stance']}] sim={top_m['similarity']:.2f}."
            )
        elif text_sigs:
            txt_clause = f"Text/Claim: {text_sigs[0]['detail']}"
        else:
            txt_clause = "Text/Claim: no caption provided."

        # 4. Graph consensus clause
        conflict_note = (
            f"SignalGraph flagged {conflict_count} cross-modality conflict(s)."
            if conflict_count > 0
            else "SignalGraph cross-modality signals align consistently."
        )

        return (
            f"Verdict {verdict} (confidence {confidence:.0%}, uncertainty {uncertainty:.0%}) "
            f"driven by {cue_text}. {meta_clause} {vis_clause} {txt_clause} {conflict_note}"
        )

    def analyze(
        self,
        media_bytes: bytes = b"",
        claim_text: str = "",
        filename: str = "",
        *,
        bypass_cache: bool = False,
        persist: bool = True,
        include_overlays: bool = True,
    ) -> dict[str, Any]:
        """Run the full SignalLens DSA pipeline on media + optional claim text."""
        start = time.perf_counter()
        sha256_hash = compute_sha256(media_bytes, claim_text)

        # 1. DSA Hash Map / Cache Lookup (O(1))
        cache_lookup_ms = 0.0
        if not bypass_cache:
            lookup_t0 = time.perf_counter()
            cached = self.cache.get(sha256_hash)
            cache_lookup_ms = round((time.perf_counter() - lookup_t0) * 1000.0, 4)
            if cached is not None:
                cached["cache_hit"] = True
                cached["cache_lookup_ms"] = cache_lookup_ms
                cached["processing_ms"] = round((time.perf_counter() - start) * 1000.0, 2)
                cached["cache_stats"] = self.cache.stats()
                return cached

            # Cold-start DB fallback to warm the in-memory Hash Cache
            db_hit = find_submission_by_hash(sha256_hash, db_path=self.db_path)
            if db_hit is not None:
                db_hit["cache_hit"] = True
                db_hit["cache_lookup_ms"] = round((time.perf_counter() - lookup_t0) * 1000.0, 4)
                db_hit["processing_ms"] = round((time.perf_counter() - start) * 1000.0, 2)
                self.cache.put(sha256_hash, db_hit)
                db_hit["cache_stats"] = self.cache.stats()
                return db_hit

        # 2. DSA Queue (collections.deque) FIFO Stage Execution: metadata -> vision -> text
        queue = AnalysisQueue()
        queue.enqueue_many(
            [
                StageTask(stage="metadata", handler=analyze_metadata, description="EXIF & container scan"),
                StageTask(stage="vision", handler=analyze_vision, description="ELA, noise & 2D FFT scan"),
                StageTask(stage="text", handler=analyze_text, description="Claim similarity & linguistic cues"),
            ]
        )

        context: dict[str, Any] = {
            "media_bytes": media_bytes,
            "claim_text": claim_text,
            "filename": filename,
            "db_path": self.db_path,
            "claim_index": self.claim_index,
            "include_overlays": include_overlays,
        }
        all_signals, stage_trace = queue.drain_and_execute(context)

        # 3. DSA Adjacency List Graph for cross-modality conflict detection
        graph = SignalGraph.build_from_signals(all_signals)
        graph_summary = graph.summary()

        # 4. DSA Max-Heap (`heapq`) for ranking top contributing signals
        max_heap = SignalMaxHeap()
        max_heap.heapify_from(all_signals)
        top_signals = max_heap.top_k(self.top_k)

        has_media = bool(media_bytes)
        has_text = bool(claim_text.strip())
        if has_media and has_text:
            media_type = "multimodal"
        elif has_media:
            media_type = "image"
        else:
            media_type = "text"

        verdict, confidence, uncertainty, summary = self._fuse_verdict(
            signals=all_signals,
            graph_summary=graph_summary,
            has_media=has_media,
            has_text=has_text,
            context=context,
        )

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        submission_uid = f"sub-{uuid.uuid4().hex[:12]}"
        created_at = utc_now_iso()

        forensics = context.get("forensics") or {
            "opencv_available": False,
            "opencv_version": "unavailable",
            "metrics": {},
            "opencv_signals": [],
            "overlays": {},
        }

        result: dict[str, Any] = {
            "submission_uid": submission_uid,
            "sha256_hash": sha256_hash,
            "filename": filename or ("text-only" if not has_media else "upload.png"),
            "media_type": media_type,
            "claim_text": claim_text,
            "verdict": verdict,
            "confidence": confidence,
            "uncertainty": uncertainty,
            "cache_hit": False,
            "cache_lookup_ms": cache_lookup_ms,
            "processing_ms": elapsed_ms,
            "stage_trace": stage_trace,
            "graph_summary": graph_summary,
            "forensics": forensics,
            "top_signals": top_signals,
            "summary": summary,
            "created_at": created_at,
            "text_backend": context.get("text_backend", self.claim_index.backend),
        }

        if persist:
            save_submission(result, top_signals, db_path=self.db_path)

        self.cache.put(sha256_hash, result)
        result["cache_stats"] = self.cache.stats()
        return result
