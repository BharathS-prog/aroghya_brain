"""Upload validation and the background OCR task for documents."""

from __future__ import annotations

import logging
from pathlib import PurePath

from starlette.concurrency import run_in_threadpool

from ..config import Settings
from ..errors import UnsupportedFileError
from ..supabase import SupabaseGateway
from .ocr import OCRService

logger = logging.getLogger(__name__)

# extension -> canonical MIME type
MIME_BY_EXTENSION = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}

# accepted MIME type -> normalized extension
EXTENSION_BY_MIME = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


def _normalize_extension(extension: str) -> str:
    return "jpg" if extension == "jpeg" else extension


def resolve_upload_type(
    filename: str | None,
    content_type: str | None,
    settings: Settings,
) -> tuple[str, str]:
    """Return (extension, MIME type) or raise UnsupportedFileError."""
    suffix = PurePath(filename or "").suffix.lower().lstrip(".")
    media_type = (content_type or "").split(";")[0].strip().lower()
    allowed = settings.allowed_extensions

    if media_type and media_type != "application/octet-stream":
        if media_type not in EXTENSION_BY_MIME:
            raise UnsupportedFileError(
                f"Unsupported content type '{media_type}'. "
                "Allowed types: PDF, JPG, JPEG, PNG and WEBP."
            )
        mime_extension = EXTENSION_BY_MIME[media_type]
        if suffix:
            if suffix not in allowed:
                raise UnsupportedFileError(
                    f"Unsupported file type '.{suffix}'. "
                    "Allowed types: PDF, JPG, JPEG, PNG and WEBP."
                )
            if _normalize_extension(suffix) != mime_extension:
                raise UnsupportedFileError("The file extension does not match the content type.")
            extension = suffix
        else:
            extension = mime_extension
    elif suffix:
        if suffix not in allowed:
            raise UnsupportedFileError(
                f"Unsupported file type '.{suffix}'. "
                "Allowed types: PDF, JPG, JPEG, PNG and WEBP."
            )
        extension = suffix
    else:
        raise UnsupportedFileError(
            "Unsupported file type. Allowed types: PDF, JPG, JPEG, PNG and WEBP."
        )

    return extension, MIME_BY_EXTENSION.get(extension, "application/octet-stream")


async def _safe_update(
    gateway: SupabaseGateway, document_id: str, patch: dict[str, object]
) -> None:
    try:
        await gateway.update("documents", patch, eq={"id": document_id})
    except Exception as exc:  # noqa: BLE001 - background task must not crash the app
        logger.error("Could not update document %s after OCR: %s", document_id, exc)


async def process_document_ocr(
    *,
    gateway: SupabaseGateway,
    document_id: str,
    file_bytes: bytes,
    content_type: str,
    filename: str,
    settings: Settings,
    ocr_service: OCRService | None = None,
) -> None:
    """Run OCR and save the text, confidence and final status on the row."""
    service = ocr_service or OCRService(settings)
    try:
        result = await run_in_threadpool(service.extract, file_bytes, content_type, filename)
    except Exception as exc:  # noqa: BLE001 - OCR failure still updates the row
        logger.warning("OCR failed for document %s: %s", document_id, exc)
        await _safe_update(
            gateway,
            document_id,
            {
                "ocr_text": "",
                "ocr_confidence": 0.0,
                "status": "needs_confirmation",
            },
        )
        return

    confidence = round(max(0.0, min(1.0, float(result.confidence))), 4)
    status = (
        "uploaded" if confidence >= settings.ocr_confirmation_threshold else "needs_confirmation"
    )
    await _safe_update(
        gateway,
        document_id,
        {
            "ocr_text": result.text,
            "ocr_confidence": confidence,
            "status": status,
        },
    )
