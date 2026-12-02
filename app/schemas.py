"""Pydantic v2 response schemas for SignalLens FastAPI endpoints."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


VerdictType = Literal["Authentic", "Manipulated", "Synthetic", "Unverifiable"]


class SignalItem(BaseModel):
    signal_key: str
    modality: str
    label: str
    polarity: str
    score: float
    weight: float
    contribution: float
    detail: str
    rank_order: int = 0


class StageTraceItem(BaseModel):
    stage: str
    status: str
    duration_ms: float
    signal_count: int
    queue_position: int = 0
    detail: str = ""


class GraphConflictItem(BaseModel):
    source: str
    target: str
    source_modality: str = ""
    target_modality: str = ""
    source_polarity: str = ""
    target_polarity: str = ""
    weight: float = 0.0
    rationale: str = ""


class GraphSummary(BaseModel):
    node_count: int = 0
    edge_count: int = 0
    conflict_count: int = 0
    support_count: int = 0
    conflict_ratio: float = 0.0
    support_components: int = 0
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    nodes: list[dict[str, Any]] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)
    adjacency_list: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)


class ForensicsPayload(BaseModel):
    opencv_available: bool = False
    opencv_version: str = "unavailable"
    metrics: dict[str, Any] = Field(default_factory=dict)
    opencv_signals: list[SignalItem] = Field(default_factory=list)
    overlays: dict[str, str] = Field(default_factory=dict)


class AnalysisResponse(BaseModel):
    submission_uid: str
    sha256_hash: str
    filename: str
    media_type: str
    claim_text: str
    verdict: VerdictType
    confidence: float
    uncertainty: float
    cache_hit: bool
    cache_lookup_ms: float = 0.0
    processing_ms: float
    stage_trace: list[StageTraceItem] = Field(default_factory=list)
    graph_summary: GraphSummary = Field(default_factory=GraphSummary)
    forensics: ForensicsPayload = Field(default_factory=ForensicsPayload)
    top_signals: list[SignalItem] = Field(default_factory=list)
    summary: str
    created_at: str
    text_backend: str = "numpy-tfidf"
    cache_stats: dict[str, Any] = Field(default_factory=dict)


class HistoryResponse(BaseModel):
    count: int
    items: list[dict[str, Any]]


class HealthResponse(BaseModel):
    status: str
    app: str
    version: str
    text_backend: str
    opencv_available: bool = False
    opencv_version: str = "unavailable"
    db_path: str
    db_stats: dict[str, Any]
    cache_stats: dict[str, Any]
