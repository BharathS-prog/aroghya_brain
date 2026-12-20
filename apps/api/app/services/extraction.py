"""Extraction flow: Document Vision -> Lab Expert -> transactional save."""

from __future__ import annotations

import math
from datetime import date
from typing import Any

from ..agents.document_vision import DocumentVisionAgent
from ..agents.lab_expert import LabExpertAgent, LabRangeTable, get_range_table
from ..agents.state import ExtractionResponse, SaveResult
from ..config import Settings
from ..errors import AgentDegradedError, ValidationAppError
from ..llm.router import LLMRouter
from ..supabase import SupabaseGateway
from .extraction_store import ExtractionStore


def _to_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def calculate_age(date_of_birth: Any, on_date: date | None) -> int | None:
    """Whole years between date of birth and a reference date."""
    born = _to_date(date_of_birth)
    if born is None or on_date is None:
        return None
    years = on_date.year - born.year - ((on_date.month, on_date.day) < (born.month, born.day))
    if years < 0 or years > 130:
        return None
    return years


def _safe_confidence(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return round(max(0.0, min(1.0, number)), 4)


class ExtractionService:
    """Run the first agents for one stored document and save the result."""

    def __init__(
        self,
        settings: Settings,
        router: LLMRouter,
        gateway: SupabaseGateway,
        *,
        range_table: LabRangeTable | None = None,
    ) -> None:
        self._settings = settings
        self._vision = DocumentVisionAgent(router, settings)
        self._lab_expert = LabExpertAgent(router, range_table or get_range_table())
        self._store = ExtractionStore(gateway)
        self._gateway = gateway

    async def extract_document(
        self,
        document: dict[str, Any],
        member: dict[str, Any],
    ) -> ExtractionResponse:
        ocr_text = str(document.get("ocr_text") or document.get("raw_text") or "")
        if not ocr_text.strip():
            raise ValidationAppError("The document has no text to extract.")

        confidence = _safe_confidence(document.get("ocr_confidence"))
        doc_date = _to_date(document.get("doc_date"))

        vision_result = await self._vision.extract(
            ocr_text=ocr_text,
            overall_ocr_confidence=confidence,
            doc_type=str(document.get("doc_type") or "other"),
            language=str(document.get("language") or "en"),
            doc_date=doc_date,
            title=str(document.get("title") or "") or None,
        )
        if vision_result.output is None:
            raise AgentDegradedError(
                "The Document Vision agent could not produce a structured document.",
                details={
                    "degraded_agents": vision_result.degraded_agents,
                    "errors": vision_result.errors,
                },
            )
        extracted = vision_result.output

        reference_date = extracted.doc_date or doc_date or date.today()
        age = calculate_age(member.get("date_of_birth"), reference_date)
        gender = member.get("gender") or extracted.patient_gender
        if extracted.patient_age is None:
            extracted.patient_age = age
        if not extracted.patient_gender and gender:
            extracted.patient_gender = str(gender)

        lab_result = await self._lab_expert.analyze(
            lab_values=extracted.lab_values,
            age=age,
            gender=str(gender) if gender else None,
        )
        if lab_result.output is None:
            raise AgentDegradedError(
                "The Lab Expert agent could not classify the results.",
                details={
                    "degraded_agents": lab_result.degraded_agents,
                    "errors": lab_result.errors,
                },
            )
        extracted.lab_values = lab_result.output.lab_values

        degraded_agents: list[str] = []
        for name in [*vision_result.degraded_agents, *lab_result.degraded_agents]:
            if name not in degraded_agents:
                degraded_agents.append(name)
        errors = [*vision_result.errors, *lab_result.errors]

        saved = SaveResult()
        if extracted.lab_values or extracted.medicines:
            saved = await self._store.save_extraction(
                family_id=str(document["family_id"]),
                member_id=str(document["member_id"]),
                document_id=str(document["id"]),
                lab_values=extracted.lab_values,
                medicines=extracted.medicines,
            )

        await self._gateway.update(
            "documents",
            {"status": extracted.status},
            eq={"id": str(document["id"])},
        )
        return ExtractionResponse(
            document=extracted,
            saved=saved,
            degraded_agents=degraded_agents,
            errors=errors,
        )
