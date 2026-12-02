"""Centralized configuration for SignalLens.

Uses environment variables with sensible local/EC2 defaults so the application
starts reliably with zero external API keys or heavy ML dependencies.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    app_name: str = "SignalLens"
    app_version: str = "1.0.0"
    host: str = os.getenv("SIGNALLENS_HOST", "0.0.0.0")
    port: int = int(os.getenv("SIGNALLENS_PORT", "8000"))
    db_path: Path = Path(os.getenv("SIGNALLENS_DB_PATH", str(BASE_DIR / "data" / "signallens.db")))
    cache_capacity: int = int(os.getenv("SIGNALLENS_CACHE_CAPACITY", "256"))
    top_k_signals: int = int(os.getenv("SIGNALLENS_TOP_K", "8"))
    max_upload_bytes: int = int(os.getenv("SIGNALLENS_MAX_UPLOAD_BYTES", str(12 * 1024 * 1024)))
    enable_heavy_ml: bool = os.getenv("SIGNALLENS_ENABLE_ML", "false").lower() in {"1", "true", "yes"}
    embedding_model: str = os.getenv("SIGNALLENS_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    seed_on_startup: bool = os.getenv("SIGNALLENS_SEED_ON_STARTUP", "true").lower() in {"1", "true", "yes"}


settings = Settings()
