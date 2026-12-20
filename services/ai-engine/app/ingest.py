"""Document ingestion service (Phase 2).

Flow for one uploaded document:

    text / file bytes -> OCR or text decode -> lab parser -> summaries
        -> documents row (processing -> extracted)
        -> lab_results rows
        -> memory chunks (summary + text chunks) with 384-dim embeddings

Every step degrades safely: without Supabase the extraction result is still
returned with persisted=False; without the embedding model the document and
lab results are saved and memory is skipped with a warning.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .config import Settings
from .embeddings import LocalEmbeddings
from .lab_parser import ParsedLabResult, find_report_date, parse_lab_results
from .memory import MemoryService
from .ocr import extract_text
from .store import StoreError, SupabaseStore
from .text_utils import chunk_text, clean_text, collapse_whitespace

logger = logging.getLogger(__name__)

_DOC_LABELS = {
    "lab_report": "Lab report",
    "prescription": "Prescription",
    "discharge_summary": "Discharge summary",
    "imaging": "Imaging report",
    "wearable_export": "Wearable export",
    "other": "Document",
}


@dataclass
class IngestResult:
    document: dict[str, Any] | None
    persisted: bool
    ocr: dict[str, Any]
    lab_results: list[dict[str, Any]] = field(default_factory=list)
    memory_chunks_written: int = 0
    summary_en: str = ""
    summary_ta: str = ""
    warnings: list[str] = field(default_factory=list)


def _fmt_number(value: float | None) -> str:
    if value is None:
        return ""
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}"


def _reading_text(lab: ParsedLabResult) -> str:
    parts = [lab.test_name, _fmt_number(lab.value_numeric)]
    if lab.unit:
        parts.append(lab.unit)
    return " ".join(parts)


def build_summaries(
    title: str,
    doc_type: str,
    labs: list[ParsedLabResult],
    text: str,
) -> tuple[str, str]:
    """Build short English and Tamil summaries without any LLM call."""
    label = _DOC_LABELS.get(doc_type, "Document")
    safe_title = collapse_whitespace(title)[:120]

    if not labs:
        excerpt = collapse_whitespace(text)[:280]
        summary_en = (
            f"{label} '{safe_title}': no lab values were recognised from the text. "
            f"Saved text starts: {excerpt}. This is not a diagnosis. "
            "Show the document to your doctor."
        )
        summary_ta = (
            f"'{safe_title}' ஆவணம் சேமிக்கப்பட்டது. இது நோய் கண்டறிதல் அல்ல; "
            "மருத்துவரிடம் காட்ட வேண்டும்."
        )
        return summary_en[:1200], summary_ta[:800]

    high = [lab for lab in labs if lab.flag in ("high", "critical_high")]
    low = [lab for lab in labs if lab.flag in ("low", "critical_low")]
    normal = [lab for lab in labs if lab.flag == "normal"]
    other = [
        lab
        for lab in labs
        if lab.flag not in ("high", "critical_high", "low", "critical_low", "normal")
    ]

    en_parts = [f"{label} '{safe_title}': {len(labs)} value(s) extracted."]
    en_parts.append("High: " + (", ".join(_reading_text(lab) for lab in high) + "." if high else "none."))
    en_parts.append("Low: " + (", ".join(_reading_text(lab) for lab in low) + "." if low else "none."))
    en_parts.append(f"Normal: {len(normal)} value(s).")
    if other:
        en_parts.append(
            "Without a usable reference range: "
            + ", ".join(lab.test_name for lab in other)
            + "."
        )
    en_parts.append(
        "These are readings from the document, not a diagnosis. Show the report to your doctor."
    )
    summary_en = " ".join(en_parts)[:1200]

    high_names = ", ".join(lab.test_name for lab in high) if high else "இல்லை"
    low_names = ", ".join(lab.test_name for lab in low) if low else "இல்லை"
    summary_ta = (
        f"'{safe_title}' ஆவணத்தில் {len(labs)} மதிப்புகள் உள்ளன. "
        f"அதிகம்: {high_names}. குறைவு: {low_names}. "
        "இது நோய் கண்டறிதல் அல்ல; மருத்துவரிடம் காட்ட வேண்டும்."
    )[:800]
    return summary_en, summary_ta


class DocumentIngestionService:
    def __init__(
        self,
        settings: Settings,
        store: SupabaseStore | None,
        embeddings: LocalEmbeddings,
        memory: MemoryService | None,
    ) -> None:
        self._settings = settings
        self._store = store
        self._embeddings = embeddings
        self._memory = memory

    async def ingest(
        self,
        *,
        family_id: str,
        member_id: str,
        doc_type: str,
        title: str,
        language: str = "en",
        doc_date: date | None = None,
        text: str | None = None,
        file_bytes: bytes | None = None,
        filename: str | None = None,
        content_type: str | None = None,
    ) -> IngestResult:
        settings = self._settings
        warnings: list[str] = []

        # 1. Source text: inline text or OCR / decode of uploaded bytes.
        if text is not None and text.strip():
            source_text = clean_text(text)
            if not source_text:
                raise ValueError("The provided text is empty")
            ocr_info: dict[str, Any] = {"method": "inline_text", "pages": 1}
            source_filename = filename
        elif file_bytes is not None:
            ocr_result = extract_text(file_bytes, filename, content_type, settings)
            source_text = ocr_result.text
            ocr_info = {
                "method": ocr_result.method,
                "pages": ocr_result.pages,
                "chars": len(source_text),
            }
            if ocr_result.languages:
                ocr_info["languages"] = ocr_result.languages
            warnings.extend(ocr_result.warnings)
            source_filename = filename
        else:
            raise ValueError("Either text or a file is required")

        if len(source_text) > settings.max_text_chars:
            source_text = source_text[: settings.max_text_chars]
            warnings.append("raw_text_truncated")

        # 2. Structured lab values and dates.
        labs = parse_lab_results(source_text)
        effective_date = doc_date or find_report_date(source_text)
        summary_en, summary_ta = build_summaries(title, doc_type, labs, source_text)
        lab_rows = [self._lab_row(lab, effective_date) for lab in labs]

        # 3. No persistence configured: return the extraction only.
        if self._store is None or self._memory is None:
            warnings.append("supabase_not_configured")
            return IngestResult(
                document=None,
                persisted=False,
                ocr=ocr_info,
                lab_results=[{**row, "id": None} for row in lab_rows],
                memory_chunks_written=0,
                summary_en=summary_en,
                summary_ta=summary_ta,
                warnings=warnings,
            )

        store = self._store
        document_id: str | None = None
        try:
            inserted_doc = await store.insert_document(
                {
                    "family_id": family_id,
                    "member_id": member_id,
                    "doc_type": doc_type,
                    "title": title,
                    "doc_date": effective_date.isoformat() if effective_date else None,
                    "language": language,
                    "status": "processing",
                    "source_file_path": source_filename,
                    "raw_text": source_text,
                }
            )
            document_id = str(inserted_doc["id"])

            inserted_labs: list[dict[str, Any]] = []
            if lab_rows:
                rows = [
                    {
                        **row,
                        "family_id": family_id,
                        "member_id": member_id,
                        "document_id": document_id,
                        "measured_at": effective_date.isoformat() if effective_date else None,
                    }
                    for row in lab_rows
                ]
                inserted_labs = await store.insert_rows("lab_results", rows)

            await store.update_document(
                document_id,
                {"status": "extracted", "summary_en": summary_en, "summary_ta": summary_ta},
            )
        except StoreError as exc:
            if document_id is not None:
                try:
                    await store.update_document(document_id, {"status": "failed"})
                except StoreError:
                    logger.warning("Could not mark document %s as failed", document_id)
            raise

        # 4. Memory: one header chunk plus overlapping text chunks.
        memory_texts = self._memory_texts(
            title=title,
            doc_type=doc_type,
            effective_date=effective_date,
            summary_en=summary_en,
            source_text=source_text,
            warnings=warnings,
        )
        memory_written = 0
        try:
            memory_result = await self._memory.remember(
                family_id=family_id,
                member_id=member_id,
                source_type="document",
                source_id=document_id,
                content=memory_texts,
                metadata={
                    "doc_type": doc_type,
                    "title": title,
                    "doc_date": effective_date.isoformat() if effective_date else None,
                    "chunk_count": len(memory_texts),
                },
            )
            memory_written = memory_result.written
            if memory_result.skipped_reason:
                warnings.append(f"memory_skipped:{memory_result.skipped_reason}")
        except StoreError as exc:
            logger.warning("Memory write failed for document %s: %s", document_id, exc)
            warnings.append("memory_write_failed")

        lab_results_out: list[dict[str, Any]] = []
        for index, row in enumerate(lab_rows):
            row_id = None
            if index < len(inserted_labs):
                row_id = inserted_labs[index].get("id")
            lab_results_out.append({**row, "id": row_id, "measured_at": row["measured_at"]})

        document_out = {
            "id": document_id,
            "family_id": family_id,
            "member_id": member_id,
            "doc_type": doc_type,
            "title": title,
            "doc_date": effective_date.isoformat() if effective_date else None,
            "language": language,
            "status": "extracted",
            "source_file_path": source_filename,
        }
        return IngestResult(
            document=document_out,
            persisted=True,
            ocr=ocr_info,
            lab_results=lab_results_out,
            memory_chunks_written=memory_written,
            summary_en=summary_en,
            summary_ta=summary_ta,
            warnings=warnings,
        )

    def _memory_texts(
        self,
        *,
        title: str,
        doc_type: str,
        effective_date: date | None,
        summary_en: str,
        source_text: str,
        warnings: list[str],
    ) -> list[str]:
        settings = self._settings
        date_part = f", {effective_date.isoformat()}" if effective_date else ""
        header = f"{title} ({doc_type}{date_part}): {summary_en}"
        max_chunks = max(1, settings.max_memory_chunks_per_document)
        body_chunks = chunk_text(
            source_text,
            max_chars=settings.memory_chunk_chars,
            overlap=settings.memory_chunk_overlap,
        )
        if len(body_chunks) > max_chunks - 1:
            body_chunks = body_chunks[: max_chunks - 1]
            warnings.append("memory_chunks_truncated")
        return [header, *body_chunks]

    @staticmethod
    def _lab_row(lab: ParsedLabResult, effective_date: date | None) -> dict[str, Any]:
        return {
            "test_name": lab.test_name,
            "test_code": lab.test_code,
            "value_numeric": lab.value_numeric,
            "unit": lab.unit,
            "reference_low": lab.reference_low,
            "reference_high": lab.reference_high,
            "reference_text": lab.reference_text,
            "flag": lab.flag,
            "measured_at": effective_date.isoformat() if effective_date else None,
        }
