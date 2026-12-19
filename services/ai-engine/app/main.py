"""FastAPI entry point for the Arogya Brain AI engine (Phase 1)."""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import __version__
from .config import Settings, get_settings
from .graph import build_graph
from .state import ArogyaGraphState

logger = logging.getLogger("arogya.ai_engine")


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


def _setup_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    _setup_logging(settings)
    app.state.settings = settings
    app.state.graph = build_graph(settings)
    logger.info(
        "AI engine started (env=%s, llm_providers=%s)",
        settings.app_env,
        ",".join(settings.configured_llm_providers) or "none",
    )
    yield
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
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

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
            degraded_agents=final_state.degraded_agents,
            errors=final_state.errors,
        )

    return app


app = create_app()
