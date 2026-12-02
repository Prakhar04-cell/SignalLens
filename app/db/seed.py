"""Seed data generator for SignalLens SQLite database.

Populates `reference_claims` with curated factual, debunked, out-of-context,
and synthetic-media reference records, plus optional realistic sample history
submissions so the UI and `/history` endpoint are immediately useful on startup.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from app.db.database import get_connection, init_db, save_submission, utc_now_iso


SEED_REFERENCE_CLAIMS = [
    {
        "claim_uid": "ref-001",
        "claim_text": "NASA James Webb Space Telescope captured deep field infrared galaxies in SMACS 0723.",
        "stance": "verified_true",
        "topic": "science",
        "source": "NASA Official Release",
        "keywords": "nasa webb telescope infrared galaxy smacs 0723 space",
    },
    {
        "claim_uid": "ref-002",
        "claim_text": "ESA Sentinel-2 satellite imagery shows seasonal river delta sediment flow in Bangladesh.",
        "stance": "verified_true",
        "topic": "earth_observation",
        "source": "Copernicus Open Archive",
        "keywords": "esa sentinel satellite river delta bangladesh sediment",
    },
    {
        "claim_uid": "ref-003",
        "claim_text": "CERN Large Hadron Collider Run 3 recorded proton-proton collisions at 13.6 TeV.",
        "stance": "verified_true",
        "topic": "physics",
        "source": "CERN Bulletin",
        "keywords": "cern lhc proton collisions 13.6 tev physics",
    },
    {
        "claim_uid": "ref-004",
        "claim_text": "Official meteorological buoy stations recorded category 4 wind speeds before coastal landfall.",
        "stance": "verified_true",
        "topic": "climate",
        "source": "NOAA Weather Archive",
        "keywords": "noaa buoy weather storm wind speed coastal landfall",
    },
    {
        "claim_uid": "ref-005",
        "claim_text": "Viral photo of a shark swimming down a flooded Houston highway after hurricane.",
        "stance": "debunked_false",
        "topic": "viral_hoax",
        "source": "FactCheck Archive",
        "keywords": "shark swimming flooded highway houston hurricane viral",
    },
    {
        "claim_uid": "ref-006",
        "claim_text": "Claim that a secret giant glass pyramid was discovered beneath the Antarctic ice sheet.",
        "stance": "debunked_false",
        "topic": "viral_hoax",
        "source": "Geophysical Survey Review",
        "keywords": "giant glass pyramid antarctic ice sheet secret discovered",
    },
    {
        "claim_uid": "ref-007",
        "claim_text": "Unedited raw smartphone photo shows purple bioluminescent clouds hovering over downtown London.",
        "stance": "debunked_false",
        "topic": "viral_hoax",
        "source": "Meteorological Visual Audit",
        "keywords": "purple bioluminescent clouds downtown london unedited smartphone",
    },
    {
        "claim_uid": "ref-008",
        "claim_text": "Doctored press conference screenshot inserts fabricated emergency curfew banner onto broadcast.",
        "stance": "manipulated_context",
        "topic": "media_splicing",
        "source": "Broadcast Verification Lab",
        "keywords": "doctored press conference screenshot curfew banner broadcast",
    },
    {
        "claim_uid": "ref-009",
        "claim_text": "Spliced protest crowd photo cloned foreground demonstrators to inflate attendance count.",
        "stance": "manipulated_context",
        "topic": "media_splicing",
        "source": "Visual Forensics Corpus",
        "keywords": "spliced protest crowd cloned demonstrators attendance",
    },
    {
        "claim_uid": "ref-010",
        "claim_text": "Old 2014 earthquake rubble photograph re-uploaded and relabeled as breaking infrastructure collapse.",
        "stance": "manipulated_context",
        "topic": "recontextualized",
        "source": "OSINT Reverse Archive",
        "keywords": "earthquake rubble 2014 relabeled breaking collapse old photo",
    },
    {
        "claim_uid": "ref-011",
        "claim_text": "AI-generated Midjourney portrait depicts fictional Pope wearing designer puffer jacket.",
        "stance": "synthetic_media",
        "topic": "generative_ai",
        "source": "Synthetic Media Registry",
        "keywords": "midjourney portrait pope designer puffer jacket ai generated",
    },
    {
        "claim_uid": "ref-012",
        "claim_text": "Diffusion-synthesized explosion near Pentagon building circulated with fabricated breaking alert.",
        "stance": "synthetic_media",
        "topic": "generative_ai",
        "source": "OSINT Synthetic Tracker",
        "keywords": "diffusion explosion pentagon building fabricated alert synthetic",
    },
    {
        "claim_uid": "ref-013",
        "claim_text": "Stable Diffusion hyper-realistic futuristic solar bridge renders circulated as real engineering site.",
        "stance": "synthetic_media",
        "topic": "generative_ai",
        "source": "C2PA Synthetic Benchmark",
        "keywords": "stable diffusion futuristic solar bridge render engineering site",
    },
    {
        "claim_uid": "ref-014",
        "claim_text": "Generative neural upscaler hallucinated street signage text in synthetic urban flooding image.",
        "stance": "synthetic_media",
        "topic": "generative_ai",
        "source": "C2PA Synthetic Benchmark",
        "keywords": "generative upscaler street signage synthetic urban flooding",
    },
]


SEED_SUBMISSIONS = [
    {
        "submission": {
            "submission_uid": "seed-sub-001",
            "sha256_hash": hashlib.sha256(b"seed-authentic-camera-capture").hexdigest(),
            "filename": "field_survey_01.jpg",
            "media_type": "multimodal",
            "claim_text": "NASA James Webb Space Telescope captured deep field infrared galaxies in SMACS 0723.",
            "verdict": "Authentic",
            "confidence": 0.89,
            "uncertainty": 0.11,
            "cache_hit": False,
            "processing_ms": 14.2,
            "stage_trace": [
                {"stage": "metadata", "status": "completed", "duration_ms": 2.1, "signal_count": 2},
                {"stage": "vision", "status": "completed", "duration_ms": 8.4, "signal_count": 2},
                {"stage": "text", "status": "completed", "duration_ms": 3.7, "signal_count": 1},
            ],
            "graph_summary": {
                "node_count": 5,
                "edge_count": 3,
                "conflict_count": 0,
                "support_count": 3,
                "conflicts": [],
            },
            "summary": "Camera metadata, natural noise residuals, and reference claim alignment corroborate authenticity.",
        },
        "signals": [
            {
                "signal_key": "text.reference_corroboration",
                "modality": "text",
                "label": "Reference claim corroboration",
                "polarity": "authentic",
                "score": 0.91,
                "weight": 0.95,
                "contribution": 0.8645,
                "detail": "Matches verified reference claim ref-001 with strong semantic overlap.",
                "rank_order": 1,
            },
            {
                "signal_key": "meta.exif_camera_present",
                "modality": "metadata",
                "label": "Valid camera EXIF tags",
                "polarity": "authentic",
                "score": 0.84,
                "weight": 0.80,
                "contribution": 0.672,
                "detail": "EXIF Make/Model and capture timestamp consistent with camera origin.",
                "rank_order": 2,
            },
            {
                "signal_key": "vision.ela_uniformity",
                "modality": "vision",
                "label": "Uniform JPEG error level",
                "polarity": "authentic",
                "score": 0.78,
                "weight": 0.85,
                "contribution": 0.663,
                "detail": "Low localized ELA variance indicates absence of post-capture splicing.",
                "rank_order": 3,
            },
        ],
    },
    {
        "submission": {
            "submission_uid": "seed-sub-002",
            "sha256_hash": hashlib.sha256(b"seed-manipulated-spliced-image").hexdigest(),
            "filename": "crowd_rally_edit.jpg",
            "media_type": "multimodal",
            "claim_text": "Spliced protest crowd photo cloned foreground demonstrators to inflate attendance count.",
            "verdict": "Manipulated",
            "confidence": 0.84,
            "uncertainty": 0.16,
            "cache_hit": False,
            "processing_ms": 18.6,
            "stage_trace": [
                {"stage": "metadata", "status": "completed", "duration_ms": 2.4, "signal_count": 2},
                {"stage": "vision", "status": "completed", "duration_ms": 11.9, "signal_count": 2},
                {"stage": "text", "status": "completed", "duration_ms": 4.3, "signal_count": 1},
            ],
            "graph_summary": {
                "node_count": 5,
                "edge_count": 3,
                "conflict_count": 1,
                "support_count": 2,
                "conflicts": [
                    {
                        "source": "meta.editor_software",
                        "target": "vision.ela_localized_spike",
                        "relation": "corroborates_tampering",
                    }
                ],
            },
            "summary": "Localized ELA spike, editor software tag, and claim match indicate post-capture manipulation.",
        },
        "signals": [
            {
                "signal_key": "vision.ela_localized_spike",
                "modality": "vision",
                "label": "Localized ELA residual spike",
                "polarity": "manipulated",
                "score": 0.89,
                "weight": 0.95,
                "contribution": 0.8455,
                "detail": "High block-to-block recompression residual variance (splice region detected).",
                "rank_order": 1,
            },
            {
                "signal_key": "meta.editor_software",
                "modality": "metadata",
                "label": "Image editor signature",
                "polarity": "manipulated",
                "score": 0.86,
                "weight": 0.85,
                "contribution": 0.731,
                "detail": "Software tag indicates raster editing tool (Adobe Photoshop).",
                "rank_order": 2,
            },
        ],
    },
    {
        "submission": {
            "submission_uid": "seed-sub-003",
            "sha256_hash": hashlib.sha256(b"seed-synthetic-diffusion-render").hexdigest(),
            "filename": "pentagon_smoke_ai.png",
            "media_type": "multimodal",
            "claim_text": "Diffusion-synthesized explosion near Pentagon building circulated with fabricated breaking alert.",
            "verdict": "Synthetic",
            "confidence": 0.87,
            "uncertainty": 0.13,
            "cache_hit": False,
            "processing_ms": 16.9,
            "stage_trace": [
                {"stage": "metadata", "status": "completed", "duration_ms": 1.9, "signal_count": 1},
                {"stage": "vision", "status": "completed", "duration_ms": 10.8, "signal_count": 2},
                {"stage": "text", "status": "completed", "duration_ms": 4.2, "signal_count": 1},
            ],
            "graph_summary": {
                "node_count": 4,
                "edge_count": 2,
                "conflict_count": 0,
                "support_count": 2,
                "conflicts": [],
            },
            "summary": "Generative metadata cues, periodic FFT artifacts, and synthetic registry match point to AI synthesis.",
        },
        "signals": [
            {
                "signal_key": "meta.ai_generator_marker",
                "modality": "metadata",
                "label": "Generative AI provenance marker",
                "polarity": "synthetic",
                "score": 0.94,
                "weight": 0.95,
                "contribution": 0.893,
                "detail": "PNG/EXIF text chunk references diffusion sampling parameters.",
                "rank_order": 1,
            },
            {
                "signal_key": "vision.fft_spectral_anomaly",
                "modality": "vision",
                "label": "High-frequency FFT grid anomaly",
                "polarity": "synthetic",
                "score": 0.81,
                "weight": 0.88,
                "contribution": 0.7128,
                "detail": "Periodic spectral peaks and unusually low sensor noise floor detected.",
                "rank_order": 2,
            },
        ],
    },
    {
        "submission": {
            "submission_uid": "seed-sub-004",
            "sha256_hash": hashlib.sha256(b"seed-unverifiable-ambiguous").hexdigest(),
            "filename": "anonymous_clip.png",
            "media_type": "text",
            "claim_text": "Unattributed local warehouse fire reported without timestamp or camera source.",
            "verdict": "Unverifiable",
            "confidence": 0.42,
            "uncertainty": 0.64,
            "cache_hit": False,
            "processing_ms": 6.4,
            "stage_trace": [
                {"stage": "metadata", "status": "skipped", "duration_ms": 0.2, "signal_count": 0},
                {"stage": "vision", "status": "skipped", "duration_ms": 0.1, "signal_count": 0},
                {"stage": "text", "status": "completed", "duration_ms": 6.1, "signal_count": 1},
            ],
            "graph_summary": {
                "node_count": 1,
                "edge_count": 0,
                "conflict_count": 0,
                "support_count": 0,
                "conflicts": [],
            },
            "summary": "Insufficient corroborating metadata, visual evidence, or matching reference claims.",
        },
        "signals": [
            {
                "signal_key": "text.low_evidence_coverage",
                "modality": "text",
                "label": "Insufficient corroborating evidence",
                "polarity": "unverifiable",
                "score": 0.68,
                "weight": 0.85,
                "contribution": 0.578,
                "detail": "No strong semantic match in reference_claims and no visual media supplied.",
                "rank_order": 1,
            }
        ],
    },
]


def seed_database(
    db_path: Path | str | None = None,
    *,
    include_sample_submissions: bool = True,
) -> dict[str, int]:
    """Initialize tables and insert idempotent seed records.

    Returns counts of newly inserted reference_claims and submissions.
    """
    target = init_db(db_path)
    inserted_claims = 0
    inserted_submissions = 0
    now = utc_now_iso()

    with get_connection(target) as conn:
        for item in SEED_REFERENCE_CLAIMS:
            existing = conn.execute(
                "SELECT 1 FROM reference_claims WHERE claim_uid = ?",
                (item["claim_uid"],),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO reference_claims (
                        claim_uid, claim_text, stance, topic, source, keywords, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["claim_uid"],
                        item["claim_text"],
                        item["stance"],
                        item["topic"],
                        item["source"],
                        item["keywords"],
                        now,
                    ),
                )
                inserted_claims += 1

    if include_sample_submissions:
        with get_connection(target) as conn:
            sub_total = int(conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0])
        if sub_total == 0:
            for sample in SEED_SUBMISSIONS:
                save_submission(sample["submission"], sample["signals"], db_path=target)
                inserted_submissions += 1

    return {
        "inserted_claims": inserted_claims,
        "inserted_submissions": inserted_submissions,
    }
