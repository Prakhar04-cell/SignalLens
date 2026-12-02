"""Text & Reference-Claim Semantic Analyzer (Stage 3 of FIFO queue).

Supports two execution backends automatically:
  1. Optional heavy ML mode (`sentence-transformers` + `faiss-cpu`) when
     `SIGNALLENS_ENABLE_ML=true` and both libraries are available locally.
  2. Deterministic lightweight NumPy TF-IDF + character/token similarity fallback
     so SignalLens starts instantaneously offline and on low-RAM EC2 servers.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from app.config import settings
from app.db.database import fetch_reference_claims


STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "of",
    "for", "to", "with", "and", "or", "by", "as", "from", "that", "this",
    "it", "after", "near", "over", "into", "shows", "show",
}

SYNTHETIC_CLAIM_KEYWORDS = (
    "midjourney",
    "stable diffusion",
    "dall-e",
    "dalle",
    "ai-generated",
    "ai generated",
    "diffusion-synthesized",
    "synthetic",
    "prompt:",
    "neural render",
)

RAW_ASSERTION_KEYWORDS = (
    "unedited",
    "original photo",
    "raw camera",
    "raw capture",
    "no edits",
    "authentic photo",
)

MANIPULATION_CLAIM_KEYWORDS = (
    "doctored",
    "photoshopped",
    "spliced",
    "cloned",
    "fabricated",
    "relabeled",
    "hoax",
)


def _tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w for w in words if len(w) > 1 and w not in STOPWORDS]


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
        "modality": "text",
        "label": label,
        "polarity": polarity,
        "score": s,
        "weight": w,
        "contribution": round(s * w, 4),
        "detail": detail,
    }


class SemanticClaimIndex:
    """Reference claim retriever with optional FAISS/SentenceTransformers and NumPy fallback."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = db_path
        self.claims: list[dict[str, Any]] = []
        self.backend: str = "numpy-tfidf"
        self._vocab: dict[str, int] = {}
        self._idf: np.ndarray | None = None
        self._doc_matrix: np.ndarray | None = None
        self._st_model: Any = None
        self._faiss_index: Any = None
        self.reload()

    def reload(self) -> None:
        """Load reference_claims from SQLite and build vector index."""
        self.claims = fetch_reference_claims(self.db_path)
        if not self.claims:
            self._vocab = {}
            self._idf = None
            self._doc_matrix = None
            return

        docs = [f"{c['claim_text']} {c.get('keywords', '')}" for c in self.claims]

        # Optional heavy ML mode (never crashes if missing)
        if settings.enable_heavy_ml:
            try:
                import faiss  # type: ignore
                from sentence_transformers import SentenceTransformer  # type: ignore

                self._st_model = SentenceTransformer(settings.embedding_model)
                embeddings = self._st_model.encode(docs, normalize_embeddings=True)
                emb_f32 = np.asarray(embeddings, dtype=np.float32)
                index = faiss.IndexFlatIP(emb_f32.shape[1])
                index.add(emb_f32)
                self._faiss_index = index
                self.backend = "sentence-transformers+faiss"
                return
            except Exception:
                self._st_model = None
                self._faiss_index = None

        self.backend = "numpy-tfidf"
        self._build_tfidf_index(docs)

    def _build_tfidf_index(self, docs: list[str]) -> None:
        tokenized = [_tokenize(doc) for doc in docs]
        df: Counter[str] = Counter()
        for toks in tokenized:
            df.update(set(toks))

        vocab = {tok: idx for idx, tok in enumerate(sorted(df.keys()))}
        n_docs = len(docs)
        n_terms = len(vocab)
        if n_terms == 0:
            self._vocab = {}
            self._idf = None
            self._doc_matrix = None
            return

        idf = np.zeros(n_terms, dtype=np.float32)
        for tok, idx in vocab.items():
            idf[idx] = math.log((1.0 + n_docs) / (1.0 + df[tok])) + 1.0

        mat = np.zeros((n_docs, n_terms), dtype=np.float32)
        for row_idx, toks in enumerate(tokenized):
            counts = Counter(toks)
            for tok, cnt in counts.items():
                col = vocab[tok]
                mat[row_idx, col] = (1.0 + math.log(cnt)) * idf[col]
            norm = float(np.linalg.norm(mat[row_idx]))
            if norm > 0:
                mat[row_idx] /= norm

        self._vocab = vocab
        self._idf = idf
        self._doc_matrix = mat

    def query(self, claim_text: str, top_k: int = 3) -> list[dict[str, Any]]:
        """Retrieve top matching reference_claims with cosine similarity scores."""
        if not claim_text.strip() or not self.claims:
            return []

        if self.backend == "sentence-transformers+faiss" and self._st_model and self._faiss_index:
            q_emb = self._st_model.encode([claim_text], normalize_embeddings=True)
            scores, indices = self._faiss_index.search(
                np.asarray(q_emb, dtype=np.float32), min(top_k, len(self.claims))
            )
            results: list[dict[str, Any]] = []
            for sim, idx in zip(scores[0], indices[0]):
                if idx < 0:
                    continue
                item = dict(self.claims[int(idx)])
                item["similarity"] = round(float(max(0.0, sim)), 4)
                results.append(item)
            return results

        if self._doc_matrix is None or self._idf is None or not self._vocab:
            return []

        q_tokens = _tokenize(claim_text)
        if not q_tokens:
            return []

        q_vec = np.zeros(len(self._vocab), dtype=np.float32)
        counts = Counter(q_tokens)
        for tok, cnt in counts.items():
            if tok in self._vocab:
                col = self._vocab[tok]
                q_vec[col] = (1.0 + math.log(cnt)) * self._idf[col]

        q_norm = float(np.linalg.norm(q_vec))
        if q_norm <= 1e-8:
            return []
        q_vec /= q_norm

        sims = self._doc_matrix @ q_vec
        q_set = set(q_tokens)

        scored: list[tuple[float, int]] = []
        for idx, sim in enumerate(sims):
            doc_tokens = set(_tokenize(f"{self.claims[idx]['claim_text']} {self.claims[idx].get('keywords', '')}"))
            jaccard = len(q_set & doc_tokens) / max(1, len(q_set | doc_tokens))
            blended = 0.78 * float(sim) + 0.22 * jaccard
            scored.append((blended, idx))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        out: list[dict[str, Any]] = []
        for sim_score, idx in scored[:top_k]:
            if sim_score <= 0.05:
                continue
            item = dict(self.claims[idx])
            item["similarity"] = round(float(sim_score), 4)
            out.append(item)
        return out


def analyze_text(context: dict[str, Any]) -> dict[str, Any]:
    """Queue stage handler for claim similarity and linguistic authenticity signals."""
    claim_text: str = (context.get("claim_text") or "").strip()
    if not claim_text:
        return {
            "status": "skipped",
            "signals": [],
            "detail": "No text claim provided; text stage skipped.",
        }

    index: SemanticClaimIndex | None = context.get("claim_index")
    if index is None:
        index = SemanticClaimIndex(db_path=context.get("db_path"))

    matches = index.query(claim_text, top_k=2)
    context["claim_matches"] = matches
    context["text_backend"] = index.backend

    signals: list[dict[str, Any]] = []
    lower_claim = claim_text.lower()

    if matches and matches[0]["similarity"] >= 0.30:
        top = matches[0]
        sim = float(top["similarity"])
        stance = top["stance"]
        if stance == "verified_true":
            signals.append(
                _make_signal(
                    "text.reference_corroboration",
                    "Verified reference claim match",
                    "authentic",
                    min(0.95, 0.52 + 0.45 * sim),
                    0.92,
                    f"Aligns with verified claim {top['claim_uid']} ({top['source']}, sim={sim:.2f}).",
                )
            )
        elif stance == "debunked_false":
            signals.append(
                _make_signal(
                    "text.debunked_claim_match",
                    "Debunked viral claim match",
                    "manipulated",
                    min(0.96, 0.56 + 0.42 * sim),
                    0.94,
                    f"Matches debunked record {top['claim_uid']} ({top['source']}, sim={sim:.2f}).",
                )
            )
        elif stance == "manipulated_context":
            signals.append(
                _make_signal(
                    "text.recontextualized_claim_match",
                    "Manipulated/recontextualized claim match",
                    "manipulated",
                    min(0.95, 0.54 + 0.44 * sim),
                    0.92,
                    f"Matches manipulated-context archive {top['claim_uid']} ({top['source']}, sim={sim:.2f}).",
                )
            )
        elif stance == "synthetic_media":
            signals.append(
                _make_signal(
                    "text.synthetic_registry_match",
                    "Synthetic media registry match",
                    "synthetic",
                    min(0.96, 0.58 + 0.40 * sim),
                    0.95,
                    f"Matches synthetic media registry {top['claim_uid']} ({top['source']}, sim={sim:.2f}).",
                )
            )
    else:
        has_media = bool(context.get("media_bytes"))
        signals.append(
            _make_signal(
                "text.unmatched_claim",
                "No reference claim corroboration",
                "unverifiable",
                0.68 if not has_media else 0.42,
                0.78 if not has_media else 0.38,
                f"Claim did not match stored reference_claims above threshold ({index.backend}).",
            )
        )

    if any(kw in lower_claim for kw in SYNTHETIC_CLAIM_KEYWORDS):
        signals.append(
            _make_signal(
                "text.synthetic_prompt_cue",
                "Synthetic origin cue in caption",
                "synthetic",
                0.84,
                0.86,
                "Text caption contains generative AI terminology.",
            )
        )

    if any(kw in lower_claim for kw in MANIPULATION_CLAIM_KEYWORDS):
        signals.append(
            _make_signal(
                "text.manipulation_cue",
                "Manipulation descriptor in caption",
                "manipulated",
                0.82,
                0.82,
                "Text explicitly references tampering, cloning, or doctored framing.",
            )
        )

    if any(kw in lower_claim for kw in RAW_ASSERTION_KEYWORDS):
        signals.append(
            _make_signal(
                "text.authenticity_assertion",
                "Caption asserts unedited origin",
                "authentic",
                0.55,
                0.38,
                "Claim asserts raw/unedited authenticity (checked against vision & metadata in SignalGraph).",
            )
        )

    return {
        "status": "completed",
        "signals": signals,
        "detail": f"Retrieved {len(matches)} claim candidate(s) via {index.backend}.",
    }
