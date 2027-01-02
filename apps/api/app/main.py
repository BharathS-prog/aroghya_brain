"""FastAPI application factory for the Arogya Brain API Core."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import __version__
from .config import Settings, get_settings
from .errors import register_exception_handlers
from .llm.router import LLMRouter
from .logging import RequestIDMiddleware, configure_logging
from .rate_limit import (
    configure_rate_limit_storage,
    limiter,
    rate_limit_storage_label,
    set_care_plan_rate_limit,
    set_emergency_public_rate_limit,
    set_emergency_rate_limit,
    set_upload_rate_limit,
)
from .routers import (
    care,
    documents,
    families,
    me,
    medications,
    medicine_safety,
    members,
    pilot,
    signup,
)
from .services.embeddings import LocalEmbeddings
from .services.error_metrics import ErrorMetrics
from .services.ocr import OCRService


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger("arogya.api")

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "Arogya Brain API: Supabase JWT auth, family and member CRUD, "
            "idempotent document upload and OCR."
        ),
    )
    app.state.settings = settings
    app.state.limiter = limiter
    app.state.ocr_service = OCRService(settings)
    app.state.llm_router = LLMRouter(settings)
    app.state.embeddings = LocalEmbeddings(settings)
    app.state.error_metrics = ErrorMetrics()
    set_upload_rate_limit(settings.upload_rate_limit)
    set_care_plan_rate_limit(settings.care_plan_rate_limit)
    set_emergency_rate_limit(settings.emergency_rate_limit)
    set_emergency_public_rate_limit(settings.emergency_public_rate_limit)
    configure_rate_limit_storage(settings)

    register_exception_handlers(app)

    # CORS is inside RequestIDMiddleware so error responses still get a request id.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestIDMiddleware)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "api",
            "version": __version__,
            "env": settings.app_env,
            "supabase_configured": settings.supabase_configured,
            "jwt_configured": settings.jwt_configured,
            "documents_bucket": settings.documents_bucket,
            "ocr_languages": settings.ocr_languages,
            "llm_provider": settings.llm_provider,
            "llm_chain": app.state.llm_router.provider_chain,
            "external_llm_allowed": settings.allow_external_llm,
            "rate_limit_storage": rate_limit_storage_label(),
            "kb_embedding_model": settings.kb_embedding_model,
            "rag_top_k": settings.rag_top_k,
            "rag_similarity_threshold": settings.rag_similarity_threshold,
            "signup_otp_configured": settings.signup_otp_configured,
            "sms_otp_required": settings.sms_otp_required,
            "timestamp": datetime.now(UTC).isoformat(),
        }

    app.include_router(families.router, prefix=settings.api_prefix)
    app.include_router(members.router, prefix=settings.api_prefix)
    app.include_router(documents.router, prefix=settings.api_prefix)
    app.include_router(documents.family_router, prefix=settings.api_prefix)
    app.include_router(medicine_safety.router, prefix=settings.api_prefix)
    app.include_router(medications.router, prefix=settings.api_prefix)
    app.include_router(care.router, prefix=settings.api_prefix)
    app.include_router(care.public_router, prefix=settings.api_prefix)
    app.include_router(me.router, prefix=settings.api_prefix)
    app.include_router(pilot.router, prefix=settings.api_prefix)
    app.include_router(pilot.public_router, prefix=settings.api_prefix)
    app.include_router(signup.router, prefix=settings.api_prefix)

    logger.info(
        "API started (env=%s, supabase_configured=%s, jwt_configured=%s)",
        settings.app_env,
        settings.supabase_configured,
        settings.jwt_configured,
    )
    return app


app = create_app()
