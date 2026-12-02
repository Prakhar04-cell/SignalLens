"""FastAPI application entrypoint for SignalLens.

Connects the HTTP API (`/health`, `/analyze`, `/history`, `/history/{id}`,
`/claims`, `/stats`, `/samples`) and serves the static frontend at `/`.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.analyzers import HAS_OPENCV, OPENCV_VERSION
from app.config import settings
from app.db import (
    fetch_history,
    fetch_reference_claims,
    fetch_submission_detail,
    get_db_stats,
    seed_database,
)
from app.pipeline import AuthenticityPipeline
from app.reports import generate_forensic_pdf
from app.schemas import AnalysisResponse, HealthResponse, HistoryResponse
from data.sample_dataset import build_labelled_dataset


STATIC_DIR = Path(__file__).resolve().parent / "static"
_SAMPLE_CATALOG: dict[str, Any] = {}


def _get_sample_catalog() -> dict[str, Any]:
    """Lazily cache four representative demo samples for quick UI testing."""
    global _SAMPLE_CATALOG
    if not _SAMPLE_CATALOG:
        all_samples = build_labelled_dataset(save_dir=None)
        wanted = {"auth-01", "manip-02", "synth-01", "unv-03"}
        _SAMPLE_CATALOG = {s.sample_id: s for s in all_samples if s.sample_id in wanted}
    return _SAMPLE_CATALOG


def create_app(
    db_path: Path | str | None = None,
    *,
    seed_startup: bool | None = None,
) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_db = Path(db_path) if db_path is not None else settings.db_path
    should_seed = settings.seed_on_startup if seed_startup is None else seed_startup

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        if should_seed:
            seed_database(resolved_db, include_sample_submissions=True)
        pipeline = AuthenticityPipeline(db_path=resolved_db)
        app_instance.state.pipeline = pipeline
        app_instance.state.db_path = resolved_db
        yield

    application = FastAPI(
        title="SignalLens API",
        description="Multimodal AI System for Digital Content Authenticity (DSA Architecture)",
        version=settings.app_version,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def _pipeline() -> AuthenticityPipeline:
        pipe = getattr(application.state, "pipeline", None)
        if pipe is None:
            if should_seed:
                seed_database(resolved_db, include_sample_submissions=True)
            pipe = AuthenticityPipeline(db_path=resolved_db)
            application.state.pipeline = pipe
            application.state.db_path = resolved_db
        return pipe

    @application.get("/", include_in_schema=False)
    def serve_frontend() -> Response:
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            return Response(
                content="SignalLens API is running. Visit /docs for OpenAPI UI.",
                media_type="text/plain",
            )
        return FileResponse(index_file)

    @application.get("/health", response_model=HealthResponse)
    def health() -> dict[str, Any]:
        pipe = _pipeline()
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": settings.app_version,
            "text_backend": pipe.claim_index.backend,
            "opencv_available": HAS_OPENCV,
            "opencv_version": OPENCV_VERSION,
            "db_path": str(pipe.db_path),
            "db_stats": get_db_stats(pipe.db_path),
            "cache_stats": pipe.cache.stats(),
        }

    @application.post("/analyze", response_model=AnalysisResponse)
    async def analyze_submission(
        file: UploadFile | None = File(default=None),
        claim_text: str = Form(default=""),
        bypass_cache: bool = Form(default=False),
    ) -> dict[str, Any]:
        media_bytes = b""
        filename = ""
        if file is not None and file.filename:
            media_bytes = await file.read()
            filename = file.filename
            if len(media_bytes) > settings.max_upload_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Uploaded file exceeds max limit ({settings.max_upload_bytes} bytes).",
                )

        cleaned_claim = claim_text.strip()
        if not media_bytes and not cleaned_claim:
            raise HTTPException(
                status_code=400,
                detail="Provide an image file, a claim_text string, or both.",
            )

        pipe = _pipeline()
        return pipe.analyze(
            media_bytes=media_bytes,
            claim_text=cleaned_claim,
            filename=filename,
            bypass_cache=bypass_cache,
            persist=True,
        )

    @application.get("/history", response_model=HistoryResponse)
    def get_history(
        limit: int = Query(default=25, ge=1, le=200),
        verdict: str | None = Query(default=None),
        q: str | None = Query(default=None),
    ) -> dict[str, Any]:
        pipe = _pipeline()
        items = fetch_history(limit=limit, verdict=verdict, query=q, db_path=pipe.db_path)
        return {"count": len(items), "items": items}

    @application.get("/history/{submission_uid}")
    def get_submission(submission_uid: str) -> dict[str, Any]:
        pipe = _pipeline()
        item = fetch_submission_detail(submission_uid, db_path=pipe.db_path)
        if item is None:
            raise HTTPException(status_code=404, detail="Submission not found.")
        return item

    @application.get("/submissions/{submission_uid}/pdf")
    def download_submission_pdf(submission_uid: str) -> Response:
        pipe = _pipeline()
        item = fetch_submission_detail(submission_uid, db_path=pipe.db_path)
        if item is None:
            raise HTTPException(status_code=404, detail="Submission not found.")
        pdf_bytes = generate_forensic_pdf(item)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="signallens-{submission_uid}.pdf"'
            },
        )

    @application.post("/reports/pdf")
    def generate_report_pdf(payload: dict[str, Any] = Body(...)) -> Response:
        if not payload or "verdict" not in payload:
            raise HTTPException(status_code=400, detail="Report payload with verdict is required.")
        uid = str(payload.get("submission_uid") or "report")
        pdf_bytes = generate_forensic_pdf(payload)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="signallens-{uid}.pdf"'
            },
        )

    @application.get("/claims")
    def get_claims() -> dict[str, Any]:
        pipe = _pipeline()
        claims = fetch_reference_claims(pipe.db_path)
        return {"count": len(claims), "items": claims}

    @application.get("/stats")
    def get_stats() -> dict[str, Any]:
        pipe = _pipeline()
        return {
            "db": get_db_stats(pipe.db_path),
            "cache": pipe.cache.stats(),
            "text_backend": pipe.claim_index.backend,
            "opencv_available": HAS_OPENCV,
            "opencv_version": OPENCV_VERSION,
        }

    @application.get("/samples")
    def list_samples() -> dict[str, Any]:
        catalog = _get_sample_catalog()
        return {
            "items": [
                {
                    "sample_id": s.sample_id,
                    "expected_verdict": s.expected_verdict,
                    "filename": s.filename,
                    "claim_text": s.claim_text,
                    "note": s.category_note,
                    "has_image": bool(s.media_bytes),
                }
                for s in catalog.values()
            ]
        }

    @application.get("/samples/{sample_id}/image")
    def get_sample_image(sample_id: str) -> Response:
        catalog = _get_sample_catalog()
        sample = catalog.get(sample_id)
        if sample is None or not sample.media_bytes:
            raise HTTPException(status_code=404, detail="Sample image not found.")
        media_type = "image/jpeg" if sample.filename.lower().endswith((".jpg", ".jpeg")) else "image/png"
        return Response(content=sample.media_bytes, media_type=media_type)

    return application


app = create_app()
