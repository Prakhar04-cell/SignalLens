"""SQLite persistence layer for SignalLens.

Manages the three core tables:
  - submissions: analyzed content records, SHA-256 digests, verdicts, and metrics
  - signals: individual multimodal signals ranked by contribution (Max-Heap output)
  - reference_claims: curated factual/debunked reference claims for semantic matching
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import settings


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_uid TEXT NOT NULL UNIQUE,
    sha256_hash TEXT NOT NULL,
    filename TEXT NOT NULL DEFAULT '',
    media_type TEXT NOT NULL DEFAULT 'multimodal',
    claim_text TEXT NOT NULL DEFAULT '',
    verdict TEXT NOT NULL CHECK (verdict IN ('Authentic', 'Manipulated', 'Synthetic', 'Unverifiable')),
    confidence REAL NOT NULL,
    uncertainty REAL NOT NULL,
    cache_hit INTEGER NOT NULL DEFAULT 0,
    processing_ms REAL NOT NULL DEFAULT 0.0,
    stage_trace_json TEXT NOT NULL DEFAULT '[]',
    graph_summary_json TEXT NOT NULL DEFAULT '{}',
    forensics_json TEXT NOT NULL DEFAULT '{}',
    summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_submissions_sha256 ON submissions(sha256_hash);
CREATE INDEX IF NOT EXISTS idx_submissions_created_at ON submissions(created_at DESC);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id INTEGER NOT NULL,
    signal_key TEXT NOT NULL,
    modality TEXT NOT NULL CHECK (modality IN ('metadata', 'vision', 'text', 'fusion')),
    label TEXT NOT NULL,
    polarity TEXT NOT NULL CHECK (polarity IN ('authentic', 'manipulated', 'synthetic', 'unverifiable', 'neutral')),
    score REAL NOT NULL,
    weight REAL NOT NULL,
    contribution REAL NOT NULL,
    detail TEXT NOT NULL,
    rank_order INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (submission_id) REFERENCES submissions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_signals_submission_id ON signals(submission_id);

CREATE TABLE IF NOT EXISTS reference_claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_uid TEXT NOT NULL UNIQUE,
    claim_text TEXT NOT NULL,
    stance TEXT NOT NULL CHECK (stance IN ('verified_true', 'debunked_false', 'manipulated_context', 'synthetic_media')),
    topic TEXT NOT NULL,
    source TEXT NOT NULL,
    keywords TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reference_claims_stance ON reference_claims(stance);
"""


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection with row factory and foreign keys enabled."""
    target = Path(db_path) if db_path is not None else settings.db_path
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> Path:
    """Initialize SQLite tables, indexes, and idempotent column migrations."""
    target = Path(db_path) if db_path is not None else settings.db_path
    target.parent.mkdir(parents=True, exist_ok=True)
    with get_connection(target) as conn:
        conn.executescript(SCHEMA_SQL)
        cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(submissions)").fetchall()
        }
        if "forensics_json" not in cols:
            conn.execute(
                "ALTER TABLE submissions ADD COLUMN forensics_json TEXT NOT NULL DEFAULT '{}'"
            )
    return target


def save_submission(
    submission: dict[str, Any],
    signals: list[dict[str, Any]],
    db_path: Path | str | None = None,
) -> int:
    """Persist an analyzed submission and its ranked signals atomically."""
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO submissions (
                submission_uid, sha256_hash, filename, media_type, claim_text,
                verdict, confidence, uncertainty, cache_hit, processing_ms,
                stage_trace_json, graph_summary_json, forensics_json, summary, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                submission["submission_uid"],
                submission["sha256_hash"],
                submission.get("filename", ""),
                submission.get("media_type", "multimodal"),
                submission.get("claim_text", ""),
                submission["verdict"],
                float(submission["confidence"]),
                float(submission["uncertainty"]),
                1 if submission.get("cache_hit") else 0,
                float(submission.get("processing_ms", 0.0)),
                json.dumps(submission.get("stage_trace", [])),
                json.dumps(submission.get("graph_summary", {})),
                json.dumps(submission.get("forensics", {})),
                submission.get("summary", ""),
                submission.get("created_at") or utc_now_iso(),
            ),
        )
        submission_id = int(cursor.lastrowid)

        for idx, sig in enumerate(signals, start=1):
            conn.execute(
                """
                INSERT INTO signals (
                    submission_id, signal_key, modality, label, polarity,
                    score, weight, contribution, detail, rank_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    submission_id,
                    sig["signal_key"],
                    sig["modality"],
                    sig["label"],
                    sig["polarity"],
                    float(sig["score"]),
                    float(sig["weight"]),
                    float(sig["contribution"]),
                    sig["detail"],
                    int(sig.get("rank_order", idx)),
                ),
            )
        return submission_id


def _row_to_submission(
    row: sqlite3.Row,
    signals: list[dict[str, Any]],
    *,
    include_overlays: bool = True,
) -> dict[str, Any]:
    """Convert a SQLite submission row and signal list to a clean dictionary."""
    raw_forensics = row["forensics_json"] if "forensics_json" in row.keys() else "{}"
    forensics = json.loads(raw_forensics or "{}")
    if not include_overlays and isinstance(forensics, dict) and "overlays" in forensics:
        forensics = {**forensics, "overlays": {}}

    return {
        "id": row["id"],
        "submission_uid": row["submission_uid"],
        "sha256_hash": row["sha256_hash"],
        "filename": row["filename"],
        "media_type": row["media_type"],
        "claim_text": row["claim_text"],
        "verdict": row["verdict"],
        "confidence": round(float(row["confidence"]), 4),
        "uncertainty": round(float(row["uncertainty"]), 4),
        "cache_hit": bool(row["cache_hit"]),
        "processing_ms": round(float(row["processing_ms"]), 2),
        "stage_trace": json.loads(row["stage_trace_json"] or "[]"),
        "graph_summary": json.loads(row["graph_summary_json"] or "{}"),
        "forensics": forensics,
        "summary": row["summary"],
        "created_at": row["created_at"],
        "top_signals": signals,
    }


def _fetch_signals_for_submission(conn: sqlite3.Connection, submission_id: int) -> list[dict[str, Any]]:
    """Fetch ordered signals belonging to a submission."""
    rows = conn.execute(
        """
        SELECT signal_key, modality, label, polarity, score, weight,
               contribution, detail, rank_order
        FROM signals
        WHERE submission_id = ?
        ORDER BY rank_order ASC, contribution DESC
        """,
        (submission_id,),
    ).fetchall()
    return [
        {
            "signal_key": r["signal_key"],
            "modality": r["modality"],
            "label": r["label"],
            "polarity": r["polarity"],
            "score": round(float(r["score"]), 4),
            "weight": round(float(r["weight"]), 4),
            "contribution": round(float(r["contribution"]), 4),
            "detail": r["detail"],
            "rank_order": int(r["rank_order"]),
        }
        for r in rows
    ]


def find_submission_by_hash(
    sha256_hash: str, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Look up the most recent submission matching a SHA-256 hash."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM submissions
            WHERE sha256_hash = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (sha256_hash,),
        ).fetchone()
        if row is None:
            return None
        signals = _fetch_signals_for_submission(conn, int(row["id"]))
        return _row_to_submission(row, signals)


def fetch_history(
    limit: int = 25,
    verdict: str | None = None,
    query: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return recent submissions with their ranked signals (optionally filtered)."""
    clauses: list[str] = []
    params: list[Any] = []
    if verdict:
        clauses.append("verdict = ?")
        params.append(verdict)
    if query and query.strip():
        like = f"%{query.strip()}%"
        clauses.append("(filename LIKE ? OR claim_text LIKE ? OR submission_uid LIKE ?)")
        params.extend([like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM submissions
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()

        results: list[dict[str, Any]] = []
        for row in rows:
            signals = _fetch_signals_for_submission(conn, int(row["id"]))
            results.append(_row_to_submission(row, signals, include_overlays=False))
        return results


def fetch_submission_detail(
    submission_uid: str, db_path: Path | str | None = None
) -> dict[str, Any] | None:
    """Fetch a single submission by its public submission_uid."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM submissions WHERE submission_uid = ?",
            (submission_uid,),
        ).fetchone()
        if row is None:
            return None
        signals = _fetch_signals_for_submission(conn, int(row["id"]))
        return _row_to_submission(row, signals)


def fetch_reference_claims(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return all reference claims stored in SQLite."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, claim_uid, claim_text, stance, topic, source, keywords, created_at
            FROM reference_claims
            ORDER BY id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def get_db_stats(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return lightweight database row counts and verdict breakdown."""
    with get_connection(db_path) as conn:
        sub_count = conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
        sig_count = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
        claim_count = conn.execute("SELECT COUNT(*) FROM reference_claims").fetchone()[0]
        verdict_rows = conn.execute(
            "SELECT verdict, COUNT(*) AS cnt FROM submissions GROUP BY verdict"
        ).fetchall()
        return {
            "submissions": int(sub_count),
            "signals": int(sig_count),
            "reference_claims": int(claim_count),
            "verdicts": {r["verdict"]: int(r["cnt"]) for r in verdict_rows},
        }
