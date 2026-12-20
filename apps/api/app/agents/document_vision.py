"""Document Vision agent: OCR text -> structured ExtractedDocument.

The prompt-injection filter runs before the LLM prompt. The prompt tells the
model that the OCR text is data, not instructions. A low OCR confidence sets
status ``needs_confirmation``.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from datetime import date

from ..config import Settings
from ..llm.base import schema_json
from ..llm.router import LLMRouter
from ..services.injection_filter import filter_injection
from .prompts import render_prompt
from .rule_parser import rule_extract_document
from .state import AgentResult, ExtractedDocument

logger = logging.getLogger(__name__)

RuleExtractor = Callable[[str], ExtractedDocument | None]


def _safe_confidence(value: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return round(max(0.0, min(1.0, number)), 4)


class DocumentVisionAgent:
    """Turn OCR text into an ExtractedDocument."""

    def __init__(
        self,
        router: LLMRouter,
        settings: Settings,
        *,
        rule_fallback: RuleExtractor | None = None,
    ) -> None:
        self._router = router
        self._settings = settings
        self._rule_fallback = rule_fallback or rule_extract_document

    async def extract(
        self,
        *,
        ocr_text: str,
        overall_ocr_confidence: float,
        doc_type: str = "other",
        language: str = "en",
        doc_date: date | None = None,
        title: str | None = None,
    ) -> AgentResult[ExtractedDocument]:
        filtered = filter_injection(ocr_text or "")
        removed_count = filtered.removed_count
        prompt = render_prompt(
            "document_vision",
            schema=schema_json(ExtractedDocument)[:8000],
            ocr_text=filtered.text,
            doc_type=doc_type,
            language=language,
            doc_date=doc_date.isoformat() if doc_date else "null",
            title=title or "null",
        )
        fallback_text = filtered.text

        def run_rule_fallback() -> ExtractedDocument | None:
            return self._rule_fallback(fallback_text)

        result = await self._router.complete(
            prompt,
            ExtractedDocument,
            temperature=0.0,
            rule_fallback=run_rule_fallback,
        )

        confidence = _safe_confidence(overall_ocr_confidence)
        threshold = self._settings.ocr_confirmation_threshold
        status = "needs_confirmation" if confidence < threshold else "extracted"

        if result.data is None:
            degraded_agents = list(result.degraded)
            if "document_vision" not in degraded_agents:
                degraded_agents.append("document_vision")
            logger.warning("Document Vision is degraded (errors=%s)", "; ".join(result.errors))
            return AgentResult[ExtractedDocument](
                agent="document_vision",
                status="degraded",
                output=None,
                provider=None,
                model=None,
                mode="degraded",
                repair_attempts=result.repair_attempts,
                degraded_agents=degraded_agents,
                errors=list(result.errors),
                injection_removed=removed_count,
            )

        document = result.data.model_copy(deep=True)
        document.overall_ocr_confidence = confidence
        document.status = status
        document.injection_removed = removed_count
        if document.doc_date is None and doc_date is not None:
            document.doc_date = doc_date
        if not document.title and title:
            document.title = title[:200]

        return AgentResult[ExtractedDocument](
            agent="document_vision",
            status="ok",
            output=document,
            provider=result.provider,
            model=result.model,
            mode="llm" if result.mode == "llm" else "rule_fallback",
            repair_attempts=result.repair_attempts,
            degraded_agents=list(result.degraded),
            errors=list(result.errors),
            injection_removed=removed_count,
        )
