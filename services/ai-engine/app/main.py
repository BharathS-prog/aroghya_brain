"""FastAPI entry point for the Arogya Brain AI engine (Phase 2).

Phase 1 endpoints: GET /health, POST /api/v1/runs.
Phase 2 adds: document ingestion (OCR + lab parsing + summaries + memory),
memory write and vector memory search, and Supabase persistence for runs.
"""

from __future__ import annotations

import base64
import binascii
import importlib.util
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Any, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import __version__
from .config import Settings, get_settings
from .embeddings import EmbeddingsUnavailableError, LocalEmbeddings
from .graph import build_graph
from .ingest import DocumentIngestionService
from .memory import MemoryService
from .ocr import EmptyDocumentError, OcrComponentUnavailableError, UnsupportedFileTypeError
from .state import ArogyaGraphState
from .store import StoreError, SupabaseStore, create_store

logger = logging.getLogger("arogya.ai_engine")

DocType = Literal[
    "lab_report", "prescription", "discharge_summary", "imaging", "wearable_export", "other"
]
Language = Literal["en", "ta", "tanglish"]
MemorySourceType = Literal[
    "document", "lab_result", "vital", "medication", "chat", "agent_run", "note"
]


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------
class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family_id: str = Field(min_length=1, max_length=128)
    member_id: str = Field(min_length=1, max_length=128)
    trigger_type: Literal["document_upload", "wearable_alert", "what_if", "voice_query"]
    raw_input: dict[str, Any] = Field(default_factory=dict)
    member_twin: dict[str, Any] = Field(default_factory=dict)


class RunResponse(BaseModel):
    run_id: str
    family_id: str
    member_id: str
    trigger_type: Literal["document_upload", "wearable_alert", "what_if", "voice_query"]
    extracted_document: dict | None = None
    specialist_outputs: dict[str, dict] = Field(default_factory=dict)
    causal_analysis: dict | None = None
    debate_log: list[dict] = Field(default_factory=list)
    foresight_simulation: dict | None = None
    safety_verdict: dict | None = None
    final_plan: dict | None = None
    confidence_score: int
    doctor_review_required: bool
    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    persisted: bool = False
    memory_chunks_written: int = 0


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family_id: UUID
    member_id: UUID
    doc_type: DocType
    title: str = Field(min_length=1, max_length=200)
    language: Language = "en"
    doc_date: date | None = None
    text: str | None = Field(default=None, description="Plain text of the document.")
    file_base64: str | None = Field(
        default=None,
        description="Base64 file bytes (text, PDF or image). Optional data: URL prefix is accepted.",
    )
    filename: str | None = Field(default=None, max_length=255)
    content_type: str | None = Field(default=None, max_length=127)

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "IngestRequest":
        has_text = bool(self.text and self.text.strip())
        has_file = bool(self.file_base64 and self.file_base64.strip())
        if has_text == has_file:
            raise ValueError("Provide exactly one of 'text' or 'file_base64'.")
        return self


class IngestedLabResult(BaseModel):
    id: str | None = None
    test_name: str
    test_code: str | None = None
    value_numeric: float | None = None
    unit: str | None = None
    reference_low: float | None = None
    reference_high: float | None = None
    reference_text: str | None = None
    flag: str
    measured_at: date | None = None


class IngestResponse(BaseModel):
    document: dict[str, Any] | None = None
    persisted: bool
    ocr: dict[str, Any]
    lab_results: list[IngestedLabResult] = Field(default_factory=list)
    memory_chunks_written: int = 0
    summary_en: str
    summary_ta: str
    warnings: list[str] = Field(default_factory=list)


class MemoryWriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family_id: UUID
    member_id: UUID | None = None
    source_type: MemorySourceType
    source_id: UUID | None = None
    content: str = Field(min_length=1, max_length=8000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemoryWriteResponse(BaseModel):
    written: int
    ids: list[str] = Field(default_factory=list)


class MemorySearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family_id: UUID
    query: str = Field(min_length=1, max_length=2000)
    member_id: UUID | None = None
    match_count: int = Field(default=5, ge=1, le=50)


class MemoryHitModel(BaseModel):
    id: str
    member_id: str | None = None
    source_type: str
    source_id: str | None = None
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    similarity: float


class MemorySearchResponse(BaseModel):
    query: str
    results: list[MemoryHitModel] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _setup_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _plan_memory_text(plan: dict[str, Any] | None) -> str:
    plan = plan or {}
    lines: list[str] = []
    title = str(plan.get("title") or "").strip()
    summary = str(plan.get("summary") or "").strip()
    if title:
        lines.append(title)
    if summary:
        lines.append(summary)
    steps = plan.get("next_steps")
    if isinstance(steps, list) and steps:
        lines.append("Next steps: " + "; ".join(str(step) for step in steps))
    return "\n".join(lines)[:4000]


def _decode_base64(payload: str, max_bytes: int) -> bytes:
    raw = payload.strip()
    if raw.startswith("data:") and "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="file_base64 is not valid base64") from exc
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File is larger than the limit of {max_bytes} bytes",
        )
    return data


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    _setup_logging(settings)
    store: SupabaseStore | None = create_store(settings)
    embeddings = LocalEmbeddings(settings)
    memory = MemoryService(settings, store, embeddings) if store is not None else None
    app.state.settings = settings
    app.state.store = store
    app.state.embeddings = embeddings
    app.state.memory = memory
    app.state.ingest = DocumentIngestionService(settings, store, embeddings, memory)
    app.state.graph = build_graph(settings)
    logger.info(
        "AI engine started (env=%s, llm_providers=%s, persistence=%s, embedding_model=%s)",
        settings.app_env,
        ",".join(settings.configured_llm_providers) or "none",
        "supabase" if store is not None else "disabled",
        settings.embedding_model,
    )
    yield
    if store is not None:
        await store.aclose()
    logger.info("AI engine stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Multi-agent family health intelligence engine. Health information only; "
            "never a diagnosis or prescription."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Internal server error",
                "error_type": type(exc).__name__,
            },
        )

    @app.get("/")
    async def root() -> dict[str, Any]:
        return {
            "service": settings.app_name,
            "version": __version__,
            "status": "ok",
            "docs": "/docs",
            "health": "/health",
        }

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "ai-engine",
            "version": __version__,
            "env": settings.app_env,
            "llm_providers": settings.configured_llm_providers,
            "supabase_configured": getattr(app.state, "store", None) is not None,
            "embedding_model": settings.embedding_model,
            "embedding_dimensions": settings.embedding_dimensions,
            "embedding_library_available": _module_available("sentence_transformers"),
            "ocr_library_available": _module_available("pytesseract"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    # -- Phase 1: supervisor run -------------------------------------------
    @app.post("/api/v1/runs", response_model=RunResponse)
    async def create_run(payload: RunRequest) -> RunResponse:
        initial_state = ArogyaGraphState(
            run_id=f"run-{uuid.uuid4()}",
            family_id=payload.family_id,
            member_id=payload.member_id,
            trigger_type=payload.trigger_type,
            raw_input=payload.raw_input,
            member_twin=payload.member_twin,
        )
        result = await app.state.graph.ainvoke(initial_state)
        if isinstance(result, ArogyaGraphState):
            final_state = result
        else:
            final_state = ArogyaGraphState.model_validate(result)

        degraded = list(final_state.degraded_agents)
        stored_degraded = list(degraded)
        persisted = False
        memory_written = 0
        store: SupabaseStore | None = getattr(app.state, "store", None)

        if store is not None:
            try:
                inserted = await store.insert_agent_run(
                    {
                        "run_id": final_state.run_id,
                        "family_id": final_state.family_id,
                        "member_id": final_state.member_id,
                        "trigger_type": final_state.trigger_type,
                        "raw_input": payload.raw_input,
                        "state": final_state.model_dump(mode="json"),
                        "causal_analysis": final_state.causal_analysis,
                        "final_plan": final_state.final_plan,
                        "confidence_score": final_state.confidence_score,
                        "doctor_review_required": True,
                        "degraded_agents": degraded,
                        "errors": final_state.errors,
                        "status": "completed",
                    }
                )
                persisted = True
                memory_text = _plan_memory_text(final_state.final_plan)
                if memory_text and getattr(app.state, "memory", None) is not None:
                    memory_result = await app.state.memory.remember(
                        family_id=final_state.family_id,
                        member_id=final_state.member_id,
                        source_type="agent_run",
                        source_id=str(inserted.get("id")) if inserted.get("id") else None,
                        content=memory_text,
                        metadata={
                            "trigger_type": final_state.trigger_type,
                            "confidence_score": final_state.confidence_score,
                        },
                    )
                    memory_written = memory_result.written
                    if memory_result.skipped_reason:
                        item = f"memory:{memory_result.skipped_reason}"
                        if item not in degraded:
                            degraded.append(item)
            except StoreError as exc:
                logger.warning("Run persistence failed for %s: %s", final_state.run_id, exc)
                if "supabase_persistence" not in degraded:
                    degraded.append("supabase_persistence")
            if persisted and degraded != stored_degraded:
                try:
                    await store.update_agent_run(final_state.run_id, {"degraded_agents": degraded})
                except StoreError:
                    logger.warning("Could not update degraded_agents for %s", final_state.run_id)

        return RunResponse(
            run_id=final_state.run_id,
            family_id=final_state.family_id,
            member_id=final_state.member_id,
            trigger_type=final_state.trigger_type,
            extracted_document=final_state.extracted_document,
            specialist_outputs=final_state.specialist_outputs,
            causal_analysis=final_state.causal_analysis,
            debate_log=final_state.debate_log,
            foresight_simulation=final_state.foresight_simulation,
            safety_verdict=final_state.safety_verdict,
            final_plan=final_state.final_plan,
            confidence_score=final_state.confidence_score,
            doctor_review_required=final_state.doctor_review_required,
            degraded_agents=degraded,
            errors=final_state.errors,
            persisted=persisted,
            memory_chunks_written=memory_written,
        )

    # -- Phase 2: document ingestion ---------------------------------------
    @app.post("/api/v1/documents/ingest", response_model=IngestResponse)
    async def ingest_document(payload: IngestRequest) -> IngestResponse:
        file_bytes: bytes | None = None
        if payload.file_base64:
            file_bytes = _decode_base64(payload.file_base64, settings.max_upload_bytes)

        service: DocumentIngestionService = app.state.ingest
        try:
            result = await service.ingest(
                family_id=str(payload.family_id),
                member_id=str(payload.member_id),
                doc_type=payload.doc_type,
                title=payload.title,
                language=payload.language,
                doc_date=payload.doc_date,
                text=payload.text,
                file_bytes=file_bytes,
                filename=payload.filename,
                content_type=payload.content_type,
            )
        except (UnsupportedFileTypeError, EmptyDocumentError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except OcrComponentUnavailableError as exc:
            raise HTTPException(status_code=503, detail=f"ocr_unavailable: {exc}") from exc
        except StoreError as exc:
            raise HTTPException(status_code=502, detail=f"supabase_write_failed: {exc}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return IngestResponse(
            document=result.document,
            persisted=result.persisted,
            ocr=result.ocr,
            lab_results=[IngestedLabResult(**row) for row in result.lab_results],
            memory_chunks_written=result.memory_chunks_written,
            summary_en=result.summary_en,
            summary_ta=result.summary_ta,
            warnings=result.warnings,
        )

    # -- Phase 2: memory write ---------------------------------------------
    @app.post("/api/v1/memory", status_code=201, response_model=MemoryWriteResponse)
    async def write_memory(payload: MemoryWriteRequest) -> MemoryWriteResponse:
        memory: MemoryService | None = getattr(app.state, "memory", None)
        if memory is None:
            raise HTTPException(status_code=503, detail="supabase_not_configured")
        try:
            result = await memory.remember(
                family_id=str(payload.family_id),
                member_id=str(payload.member_id) if payload.member_id else None,
                source_type=payload.source_type,
                source_id=str(payload.source_id) if payload.source_id else None,
                content=payload.content,
                metadata=payload.metadata,
            )
        except StoreError as exc:
            raise HTTPException(status_code=502, detail=f"supabase_write_failed: {exc}") from exc
        if result.skipped_reason:
            raise HTTPException(status_code=503, detail=result.skipped_reason)
        return MemoryWriteResponse(written=result.written, ids=result.ids)

    # -- Phase 2: memory search ---------------------------------------------
    @app.post("/api/v1/memory/search", response_model=MemorySearchResponse)
    async def search_memory(payload: MemorySearchRequest) -> MemorySearchResponse:
        memory: MemoryService | None = getattr(app.state, "memory", None)
        if memory is None:
            raise HTTPException(status_code=503, detail="supabase_not_configured")
        try:
            hits = await memory.search(
                family_id=str(payload.family_id),
                query=payload.query,
                member_id=str(payload.member_id) if payload.member_id else None,
                match_count=payload.match_count,
            )
        except EmbeddingsUnavailableError as exc:
            raise HTTPException(status_code=503, detail=f"embeddings_unavailable: {exc}") from exc
        except StoreError as exc:
            raise HTTPException(status_code=502, detail=f"supabase_read_failed: {exc}") from exc
        return MemorySearchResponse(
            query=payload.query,
            results=[
                MemoryHitModel(
                    id=hit.id,
                    member_id=hit.member_id,
                    source_type=hit.source_type,
                    source_id=hit.source_id,
                    content=hit.content,
                    metadata=hit.metadata,
                    similarity=hit.similarity,
                )
                for hit in hits
            ],
        )

    return app


app = create_app()
