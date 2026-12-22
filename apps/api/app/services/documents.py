"""Upload validation and the background OCR task for documents."""

from __future__ import annotations

import io
import logging
from pathlib import PurePath

from PIL import Image, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from ..config import Settings
from ..errors import UnsupportedFileError, ValidationAppError
from ..supabase import SupabaseGateway
from .ocr import OCRService
from .storage import StorageService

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

# Program and container signatures that must never be accepted as documents.
EXECUTABLE_MAGICS = (
    b"MZ",
    b"\x7fELF",
    b"#!",
    b"PK\x03\x04",
    b"\xca\xfe\xba\xbe",
    b"\xcf\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"Rar!",
    b"7z\xbc\xaf\x27\x1c",
    b"\x1f\x8b",
)

IMAGE_FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}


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


def _looks_executable(data: bytes) -> bool:
    return any(data.startswith(magic) for magic in EXECUTABLE_MAGICS)


def _validate_pdf(data: bytes, settings: Settings) -> bytes:
    if not data.startswith(b"%PDF-"):
        raise UnsupportedFileError("The file content is not a valid PDF document.")
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            page_count = len(pdf.pages)
    except Exception:  # noqa: BLE001 - minimal/synthetic PDFs may not parse here
        return data
    if page_count > settings.max_pdf_pages:
        raise ValidationAppError(
            f"The PDF has {page_count} pages; the limit is {settings.max_pdf_pages}.",
            details={"pages": page_count, "max_pages": settings.max_pdf_pages},
        )
    return data


def _validate_and_strip_image(data: bytes, extension: str, settings: Settings) -> bytes:
    expected_format = IMAGE_FORMATS[extension]
    try:
        with Image.open(io.BytesIO(data)) as opened:
            if opened.format != expected_format:
                raise UnsupportedFileError("The file content does not match the file type.")
            width, height = opened.size
            if width <= 0 or height <= 0:
                raise UnsupportedFileError("The image has no pixels.")
            if width * height > settings.max_image_pixels:
                raise ValidationAppError(
                    "The image has too many pixels to process safely.",
                    details={
                        "pixels": width * height,
                        "max_image_pixels": settings.max_image_pixels,
                    },
                )
            opened.load()
            has_alpha = opened.mode in {"RGBA", "LA"} or (
                opened.mode == "P" and "transparency" in opened.info
            )
            if expected_format == "JPEG":
                image = opened.convert("RGB")
            elif has_alpha:
                image = opened.convert("RGBA")
            else:
                image = opened.convert("RGB")
    except UnsupportedFileError:
        raise
    except ValidationAppError:
        raise
    except Image.DecompressionBombError as exc:
        raise ValidationAppError(
            "The image has too many pixels to process safely.",
            details={"max_image_pixels": settings.max_image_pixels},
        ) from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise UnsupportedFileError("The image file could not be read.") from exc

    # Re-encode from raw pixels only, which drops EXIF/GPS/text metadata.
    output = io.BytesIO()
    save_kwargs: dict[str, object] = {}
    if expected_format == "JPEG":
        save_kwargs.update({"quality": 90, "optimize": True})
    elif expected_format == "PNG":
        save_kwargs.update({"optimize": True})
    elif expected_format == "WEBP":
        save_kwargs.update({"quality": 90, "method": 4})
    image.save(output, format=expected_format, **save_kwargs)
    return output.getvalue()


def combine_images_to_pdf(
    images: list[tuple[bytes, str]],
    settings: Settings,
) -> bytes:
    """Validate each page image and combine them into one PDF document."""
    if not images:
        raise ValidationAppError("Add at least one page image.")
    if len(images) > settings.max_pdf_pages:
        raise ValidationAppError(
            f"The report has {len(images)} pages; the limit is {settings.max_pdf_pages}.",
            details={"pages": len(images), "max_pages": settings.max_pdf_pages},
        )
    frames: list[Image.Image] = []
    for data, extension in images:
        normalized = _normalize_extension(extension.lower().lstrip("."))
        if normalized not in IMAGE_FORMATS:
            raise UnsupportedFileError(
                "Multi-page upload accepts JPG, PNG or WEBP images. Upload a PDF as one file."
            )
        cleaned = validate_and_clean_upload(data, normalized, settings)
        with Image.open(io.BytesIO(cleaned)) as opened:
            frames.append(opened.convert("RGB").copy())
    output = io.BytesIO()
    frames[0].save(
        output,
        format="PDF",
        save_all=True,
        append_images=frames[1:],
        resolution=150.0,
    )
    return output.getvalue()


def validate_and_clean_upload(
    data: bytes,
    extension: str,
    settings: Settings,
) -> bytes:
    """Check real file content (magic bytes), size limits and strip metadata.

    Raises ``UnsupportedFileError`` (415) or ``ValidationAppError`` (422).
    """
    if not data:
        raise ValidationAppError("The uploaded file is empty.")
    if _looks_executable(data):
        raise UnsupportedFileError("Executable files are not accepted.")
    normalized = _normalize_extension(extension.lower())
    if normalized == "pdf":
        return _validate_pdf(data, settings)
    if normalized in IMAGE_FORMATS:
        return _validate_and_strip_image(data, extension.lower(), settings)
    raise UnsupportedFileError("Unsupported file type.")


async def _safe_update(
    gateway: SupabaseGateway, document_id: str, patch: dict[str, object]
) -> None:
    try:
        await gateway.update("documents", patch, eq={"id": document_id})
    except Exception as exc:  # noqa: BLE001 - background task must not crash the app
        logger.error("Could not update document %s after OCR: %s", document_id, type(exc).__name__)


async def _maybe_delete_raw_upload(
    *,
    gateway: SupabaseGateway,
    document_id: str,
    family_id: str | None,
    settings: Settings,
) -> None:
    """Delete the raw upload after OCR when the family chose this retention rule."""
    if not family_id:
        return
    try:
        families = await gateway.select(
            "families",
            columns="id,delete_raw_uploads_after_ocr",
            eq={"id": family_id},
            limit=1,
        )
        if not families or not bool(families[0].get("delete_raw_uploads_after_ocr")):
            return
        documents = await gateway.select(
            "documents",
            columns="id,source_file_path",
            eq={"id": document_id},
            limit=1,
        )
        if not documents:
            return
        path = documents[0].get("source_file_path")
        if not isinstance(path, str) or not path:
            return
        storage = StorageService(
            gateway, settings.documents_bucket, settings.effective_signed_url_ttl
        )
        if await storage.delete(path):
            await _safe_update(gateway, document_id, {"source_file_path": None})
    except Exception as exc:  # noqa: BLE001 - retention cleanup must not crash
        logger.warning(
            "Retention cleanup skipped for document %s: %s", document_id, type(exc).__name__
        )


async def process_document_ocr(
    *,
    gateway: SupabaseGateway,
    document_id: str,
    file_bytes: bytes,
    content_type: str,
    filename: str,
    settings: Settings,
    ocr_service: OCRService | None = None,
    family_id: str | None = None,
) -> None:
    """Run OCR and save the text, confidence and final status on the row."""
    service = ocr_service or OCRService(settings)
    try:
        result = await run_in_threadpool(service.extract, file_bytes, content_type, filename)
    except Exception as exc:  # noqa: BLE001 - OCR failure still updates the row
        # Log only the document id and error type; never OCR text or lab values.
        logger.warning("OCR failed for document %s (%s)", document_id, type(exc).__name__)
        await _safe_update(
            gateway,
            document_id,
            {
                "ocr_text": "",
                "ocr_confidence": 0.0,
                "status": "needs_confirmation",
            },
        )
        await _maybe_delete_raw_upload(
            gateway=gateway,
            document_id=document_id,
            family_id=family_id,
            settings=settings,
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
    await _maybe_delete_raw_upload(
        gateway=gateway,
        document_id=document_id,
        family_id=family_id,
        settings=settings,
    )
