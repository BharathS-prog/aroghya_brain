"""Document upload with SHA-256 idempotency and background OCR."""

from __future__ import annotations

import hashlib
import logging
import math
from datetime import date
from pathlib import PurePath
from typing import Annotated, Any
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Request,
    UploadFile,
    status,
)

from ..agents.guidance import member_age_on
from ..agents.lab_expert import classify_with_rule, get_range_table, select_range
from ..agents.state import ExtractionResponse
from ..config import Settings
from ..deps import (
    AuthUser,
    get_current_user,
    get_supabase,
    require_family_role,
)
from ..errors import (
    DatabaseError,
    DuplicateDocumentError,
    FileTooLargeError,
    NotFoundError,
    UnsupportedFileError,
    ValidationAppError,
)
from ..llm.router import LLMRouter
from ..rate_limit import get_upload_rate_limit, limiter
from ..schemas import (
    DocType,
    DocumentExtractionOut,
    DocumentOut,
    ExtractionReviewRequest,
    ExtractionReviewResponse,
    LabResultOut,
    Language,
    MedicationOut,
    SignedUrlResponse,
)
from ..services.documents import (
    combine_images_to_pdf,
    process_document_ocr,
    resolve_upload_type,
    validate_and_clean_upload,
)
from ..services.extraction import ExtractionService
from ..services.plans import enforce_upload_limit
from ..services.storage import StorageService
from ..supabase import SupabaseGateway

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])
family_router = APIRouter(prefix="/families", tags=["documents"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]

ALLOWED_LAB_FLAGS = {
    "low",
    "normal",
    "borderline",
    "high",
    "critical",
    "critical_low",
    "critical_high",
    "unknown",
}


def _float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


async def _load_document(
    gateway: SupabaseGateway,
    user: AuthUser,
    document_id: UUID,
    *,
    write: bool = False,
) -> dict[str, Any]:
    rows = await gateway.select("documents", columns="*", eq={"id": str(document_id)}, limit=1)
    if not rows:
        raise NotFoundError("Document not found.")
    document = rows[0]
    await require_family_role(gateway, user, str(document["family_id"]), write=write)
    return document


async def _document_rows(
    gateway: SupabaseGateway, document: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    scope = {
        "document_id": str(document["id"]),
        "family_id": str(document["family_id"]),
        "member_id": str(document["member_id"]),
    }
    lab_rows = await gateway.select("lab_results", columns="*", eq=scope, order="created_at.asc")
    med_rows = await gateway.select("medications", columns="*", eq=scope, order="created_at.asc")
    return lab_rows, med_rows


def _all_confirmed(lab_rows: list[dict[str, Any]], med_rows: list[dict[str, Any]]) -> bool:
    rows = [*lab_rows, *med_rows]
    return bool(rows) and all(bool(row.get("confirmed_by_user")) for row in rows)


async def _find_duplicate(gateway: SupabaseGateway, member_id: str, file_hash: str) -> dict | None:
    rows = await gateway.select(
        "documents",
        columns="*",
        eq={"member_id": member_id, "file_hash": file_hash},
        limit=1,
    )
    return rows[0] if rows else None


@router.post(
    "/upload",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit(get_upload_rate_limit)
async def upload_document(
    request: Request,
    background_tasks: BackgroundTasks,
    family_id: Annotated[UUID, Form(...)],
    member_id: Annotated[UUID, Form(...)],
    file: Annotated[UploadFile, File(...)],
    user: CurrentUser,
    gateway: Gateway,
    doc_type: Annotated[DocType, Form()] = "other",
    title: Annotated[str | None, Form(max_length=200)] = None,
    language: Annotated[Language, Form()] = "en",
    doc_date: Annotated[date | None, Form()] = None,
) -> DocumentOut:
    settings: Settings = request.app.state.settings
    max_bytes = settings.max_upload_bytes

    # Size check before reading the full file into memory.
    if file.size is not None and file.size > max_bytes:
        raise FileTooLargeError(
            f"The uploaded file is larger than the {max_bytes} byte limit.",
            details={"max_bytes": max_bytes, "size": file.size},
        )
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise FileTooLargeError(
            f"The uploaded file is larger than the {max_bytes} byte limit.",
            details={"max_bytes": max_bytes},
        )
    if not data:
        raise ValidationAppError("The uploaded file is empty.")

    filename = (file.filename or "upload").strip() or "upload"
    extension, mime_type = resolve_upload_type(filename, file.content_type, settings)

    await require_family_role(gateway, user, str(family_id), write=True)
    await enforce_upload_limit(gateway, user.id)
    member_rows = await gateway.select(
        "family_members",
        columns="id",
        eq={"id": str(member_id), "family_id": str(family_id)},
        limit=1,
    )
    if not member_rows:
        raise NotFoundError("Family member not found.")

    # Check the real file content (magic bytes, executable files, page and
    # pixel limits) and drop image metadata such as EXIF/GPS before storage.
    data = validate_and_clean_upload(data, extension, settings)

    digest = hashlib.sha256(data).hexdigest()
    existing = await _find_duplicate(gateway, str(member_id), digest)
    if existing is not None:
        raise DuplicateDocumentError(details={"document": existing})

    storage = StorageService(
        gateway,
        settings.documents_bucket,
        settings.effective_signed_url_ttl,
    )
    stored = await storage.upload_document(
        family_id=str(family_id),
        member_id=str(member_id),
        extension=extension,
        data=data,
        content_type=mime_type,
    )

    raw_title = (title or "").strip() or PurePath(filename).stem.strip() or "Uploaded document"
    row = {
        "family_id": str(family_id),
        "member_id": str(member_id),
        "uploaded_by": user.id,
        "doc_type": doc_type,
        "title": raw_title[:200],
        "doc_date": doc_date.isoformat() if doc_date else None,
        "language": language,
        "status": "processing",
        "source_file_path": stored.full_path,
        "file_hash": digest,
        "file_name": filename,
        "mime_type": mime_type,
        "file_size_bytes": len(data),
    }
    try:
        inserted = await gateway.insert("documents", row)
    except DatabaseError as exc:
        duplicate = None
        if exc.upstream_status == 409 or "23505" in str(exc):
            duplicate = await _find_duplicate(gateway, str(member_id), digest)
        await storage.delete(stored.full_path)
        if duplicate is not None:
            raise DuplicateDocumentError(details={"document": duplicate}) from exc
        raise
    except Exception:
        await storage.delete(stored.full_path)
        raise

    if not inserted:
        await storage.delete(stored.full_path)
        raise DatabaseError("Supabase did not return the created document row.")
    document = inserted[0]

    background_tasks.add_task(
        process_document_ocr,
        gateway=gateway,
        document_id=str(document["id"]),
        file_bytes=data,
        content_type=mime_type,
        filename=filename,
        settings=settings,
        ocr_service=getattr(request.app.state, "ocr_service", None),
        family_id=str(family_id),
    )
    return DocumentOut.model_validate(document)


@router.post(
    "/upload-multipage",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit(get_upload_rate_limit)
async def upload_multipage_document(
    request: Request,
    background_tasks: BackgroundTasks,
    family_id: Annotated[UUID, Form(...)],
    member_id: Annotated[UUID, Form(...)],
    files: Annotated[list[UploadFile], File(...)],
    user: CurrentUser,
    gateway: Gateway,
    doc_type: Annotated[DocType, Form()] = "lab_report",
    title: Annotated[str | None, Form(max_length=200)] = None,
    language: Annotated[Language, Form()] = "en",
    doc_date: Annotated[date | None, Form()] = None,
) -> DocumentOut:
    """Combine several page photos (JPG/PNG/WEBP) into one PDF document."""
    settings: Settings = request.app.state.settings
    if not files:
        raise ValidationAppError("Add at least one page image.")
    if len(files) > settings.max_pdf_pages:
        raise ValidationAppError(
            f"The report has {len(files)} pages; the limit is {settings.max_pdf_pages}.",
            details={"pages": len(files), "max_pages": settings.max_pdf_pages},
        )
    await require_family_role(gateway, user, str(family_id), write=True)
    await enforce_upload_limit(gateway, user.id)
    member_rows = await gateway.select(
        "family_members",
        columns="id",
        eq={"id": str(member_id), "family_id": str(family_id)},
        limit=1,
    )
    if not member_rows:
        raise NotFoundError("Family member not found.")

    images: list[tuple[bytes, str]] = []
    total_bytes = 0
    first_name = "report"
    for index, upload in enumerate(files):
        filename = (upload.filename or f"page-{index + 1}.jpg").strip()
        extension, _mime = resolve_upload_type(filename, upload.content_type, settings)
        if extension == "pdf":
            raise UnsupportedFileError(
                "Multi-page upload accepts JPG, PNG or WEBP images. Upload a PDF as one file."
            )
        data = await upload.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise FileTooLargeError(
                f"A page is larger than the {settings.max_upload_bytes} byte limit.",
                details={"max_bytes": settings.max_upload_bytes},
            )
        total_bytes += len(data)
        if total_bytes > settings.max_upload_bytes:
            raise FileTooLargeError(
                f"The combined pages are larger than the {settings.max_upload_bytes} byte limit.",
                details={"max_bytes": settings.max_upload_bytes},
            )
        if index == 0:
            first_name = PurePath(filename).stem.strip() or first_name
        images.append((data, extension))

    pdf_bytes = combine_images_to_pdf(images, settings)
    if len(pdf_bytes) > settings.max_upload_bytes:
        raise FileTooLargeError(
            f"The combined PDF is larger than the {settings.max_upload_bytes} byte limit.",
            details={"max_bytes": settings.max_upload_bytes},
        )
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    existing = await _find_duplicate(gateway, str(member_id), digest)
    if existing is not None:
        raise DuplicateDocumentError(details={"document": existing})

    storage = StorageService(
        gateway,
        settings.documents_bucket,
        settings.effective_signed_url_ttl,
    )
    stored = await storage.upload_document(
        family_id=str(family_id),
        member_id=str(member_id),
        extension="pdf",
        data=pdf_bytes,
        content_type="application/pdf",
    )
    raw_title = (title or "").strip() or first_name[:200] or "Multipage report"
    row = {
        "family_id": str(family_id),
        "member_id": str(member_id),
        "uploaded_by": user.id,
        "doc_type": doc_type,
        "title": raw_title[:200],
        "doc_date": doc_date.isoformat() if doc_date else None,
        "language": language,
        "status": "processing",
        "source_file_path": stored.full_path,
        "file_hash": digest,
        "file_name": f"{first_name[:120] or 'report'}.pdf",
        "mime_type": "application/pdf",
        "file_size_bytes": len(pdf_bytes),
    }
    try:
        inserted = await gateway.insert("documents", row)
    except Exception:
        await storage.delete(stored.full_path)
        raise
    if not inserted:
        await storage.delete(stored.full_path)
        raise DatabaseError("Supabase did not return the created document row.")
    document = inserted[0]
    background_tasks.add_task(
        process_document_ocr,
        gateway=gateway,
        document_id=str(document["id"]),
        file_bytes=pdf_bytes,
        content_type="application/pdf",
        filename=row["file_name"],
        settings=settings,
        ocr_service=getattr(request.app.state, "ocr_service", None),
        family_id=str(family_id),
    )
    return DocumentOut.model_validate(document)


@router.get("/{document_id}/signed-url", response_model=SignedUrlResponse)
async def get_document_signed_url(
    request: Request,
    document_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> SignedUrlResponse:
    settings: Settings = request.app.state.settings
    rows = await gateway.select("documents", columns="*", eq={"id": str(document_id)}, limit=1)
    if not rows:
        raise NotFoundError("Document not found.")
    document = rows[0]
    await require_family_role(gateway, user, str(document["family_id"]))

    source_file_path = document.get("source_file_path")
    if not isinstance(source_file_path, str) or not source_file_path:
        raise NotFoundError("The document has no stored file.")
    storage = StorageService(
        gateway,
        settings.documents_bucket,
        settings.effective_signed_url_ttl,
    )
    url = await storage.signed_url(source_file_path)
    return SignedUrlResponse(url=url, expires_in=settings.effective_signed_url_ttl)


@router.post("/{document_id}/extract", response_model=ExtractionResponse)
async def extract_document(
    request: Request,
    document_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> ExtractionResponse:
    """Structure a stored document with Document Vision and classify its values."""
    settings: Settings = request.app.state.settings
    rows = await gateway.select("documents", columns="*", eq={"id": str(document_id)}, limit=1)
    if not rows:
        raise NotFoundError("Document not found.")
    document = rows[0]
    await require_family_role(gateway, user, str(document["family_id"]), write=True)

    members = await gateway.select(
        "family_members",
        columns="*",
        eq={"id": str(document["member_id"]), "family_id": str(document["family_id"])},
        limit=1,
    )
    if not members:
        raise NotFoundError("Family member not found.")

    llm_router: LLMRouter | None = getattr(request.app.state, "llm_router", None)
    service = ExtractionService(settings, llm_router or LLMRouter(settings), gateway)
    return await service.extract_document(document, members[0])


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> DocumentOut:
    """Read one document (any family member)."""
    document = await _load_document(gateway, user, document_id)
    return DocumentOut.model_validate(document)


@router.get("/{document_id}/extraction", response_model=DocumentExtractionOut)
async def get_document_extraction(
    document_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> DocumentExtractionOut:
    """Read one document with its extracted lab values and medicines."""
    document = await _load_document(gateway, user, document_id)
    lab_rows, med_rows = await _document_rows(gateway, document)
    return DocumentExtractionOut(
        document=DocumentOut.model_validate(document),
        lab_results=[LabResultOut.model_validate(row) for row in lab_rows],
        medications=[MedicationOut.model_validate(row) for row in med_rows],
        all_confirmed=_all_confirmed(lab_rows, med_rows),
    )


@router.patch("/{document_id}/extraction", response_model=ExtractionReviewResponse)
async def review_document_extraction(
    document_id: UUID,
    payload: ExtractionReviewRequest,
    user: CurrentUser,
    gateway: Gateway,
) -> ExtractionReviewResponse:
    """Edit extracted lab values and medicines, and confirm all rows.

    Edits run through the ``review_document_extraction`` SQL function so the
    update and the confirm step happen in one transaction. When a test name
    and numeric value match ``lab_ranges.json``, the flag is recomputed for
    the member's age and gender instead of trusting the edited text.
    """
    document = await _load_document(gateway, user, document_id, write=True)
    family_id = str(document["family_id"])
    member_id = str(document["member_id"])
    document_key = str(document["id"])

    members = await gateway.select(
        "family_members",
        columns="*",
        eq={"id": member_id, "family_id": family_id},
        limit=1,
    )
    if not members:
        raise NotFoundError("Family member not found.")
    member = members[0]
    age = member_age_on(member.get("date_of_birth"))
    gender = member.get("gender")
    table = get_range_table()

    current_labs, current_meds = await _document_rows(gateway, document)
    labs_by_id = {str(row["id"]): row for row in current_labs}
    meds_by_id = {str(row["id"]): row for row in current_meds}

    lab_payload: list[dict[str, Any]] = []
    seen_labs: set[str] = set()
    for edit in payload.lab_results:
        if edit.id in seen_labs:
            raise ValidationAppError("Duplicate lab result id in the request.")
        seen_labs.add(edit.id)
        existing = labs_by_id.get(edit.id)
        if existing is None:
            raise NotFoundError("Lab result not found in this document.")
        previous_name = str(existing.get("test_name") or "").strip()
        previous_numeric = _float_or_none(existing.get("value_numeric"))
        previous_text = str(existing.get("value_text") or "").strip() or None
        merged: dict[str, Any] = {
            "id": edit.id,
            "test_name": existing.get("test_name"),
            "test_code": existing.get("test_code"),
            "value_numeric": _float_or_none(existing.get("value_numeric")),
            "value_text": existing.get("value_text"),
            "unit": existing.get("unit"),
            "reference_low": _float_or_none(existing.get("reference_low")),
            "reference_high": _float_or_none(existing.get("reference_high")),
            "reference_text": existing.get("reference_text"),
            "flag": str(existing.get("flag") or "unknown"),
            "measured_at": existing.get("measured_at"),
        }
        merged.update(edit.model_dump(exclude_unset=True, exclude={"id"}, mode="json"))
        test_name = str(merged.get("test_name") or "").strip()
        if not test_name:
            raise ValidationAppError("test_name cannot be empty.")
        merged["test_name"] = test_name[:160]
        value_numeric = _float_or_none(merged.get("value_numeric"))
        value_text = str(merged.get("value_text") or "").strip() or None
        if value_numeric is None and value_text is None:
            raise ValidationAppError("A lab value needs value_numeric or value_text.")
        merged["value_numeric"] = value_numeric
        merged["value_text"] = value_text
        reference_low = _float_or_none(merged.get("reference_low"))
        reference_high = _float_or_none(merged.get("reference_high"))
        if (
            reference_low is not None
            and reference_high is not None
            and reference_low > reference_high
        ):
            raise ValidationAppError("reference_low cannot be higher than reference_high.")
        merged["reference_low"] = reference_low
        merged["reference_high"] = reference_high
        number = value_numeric
        if number is None and value_text:
            number = _float_or_none(value_text.replace(",", ""))
        changed_inputs = (
            test_name.lower() != previous_name.lower()
            or value_numeric != previous_numeric
            or value_text != previous_text
        )
        flag = str(merged.get("flag") or "unknown")
        matched_rule = False
        test = table.match(test_name)
        if test is not None and number is not None:
            rule = select_range(test, age=age, gender=gender)
            if rule is not None:
                flag = classify_with_rule(float(number), rule)
                matched_rule = True
        if not matched_rule and changed_inputs:
            # The old flag describes the old value or test name, so clear it.
            flag = "unknown"
        merged["flag"] = flag if flag in ALLOWED_LAB_FLAGS else "unknown"
        measured = merged.get("measured_at")
        merged["measured_at"] = str(measured)[:10] if measured else None
        lab_payload.append(merged)

    med_payload: list[dict[str, Any]] = []
    seen_meds: set[str] = set()
    for edit in payload.medications:
        if edit.id in seen_meds:
            raise ValidationAppError("Duplicate medicine id in the request.")
        seen_meds.add(edit.id)
        existing = meds_by_id.get(edit.id)
        if existing is None:
            raise NotFoundError("Medicine not found in this document.")
        merged = {
            "id": edit.id,
            "name": existing.get("name"),
            "dosage": existing.get("dosage"),
            "frequency": existing.get("frequency"),
            "route": existing.get("route") or "oral",
            "purpose": existing.get("purpose"),
            "prescriber": existing.get("prescriber"),
            "start_date": existing.get("start_date"),
            "end_date": existing.get("end_date"),
            "is_active": existing.get("is_active", True),
        }
        merged.update(edit.model_dump(exclude_unset=True, exclude={"id"}, mode="json"))
        name = str(merged.get("name") or "").strip()
        if not name:
            raise ValidationAppError("Medicine name cannot be empty.")
        merged["name"] = name[:160]
        merged["route"] = (str(merged.get("route") or "").strip() or "oral")[:40]
        if merged.get("is_active") is None:
            raise ValidationAppError("is_active cannot be null.")
        merged["is_active"] = bool(merged.get("is_active"))
        for field_name, max_len in (
            ("dosage", 120),
            ("frequency", 200),
            ("purpose", 200),
            ("prescriber", 160),
        ):
            raw = merged.get(field_name)
            text = str(raw).strip() if raw is not None else ""
            merged[field_name] = text[:max_len] or None
        for field_name in ("start_date", "end_date"):
            raw = merged.get(field_name)
            merged[field_name] = str(raw)[:10] if raw else None
        if (
            merged["start_date"]
            and merged["end_date"]
            and merged["end_date"] < merged["start_date"]
        ):
            raise ValidationAppError("end_date cannot be before start_date.")
        med_payload.append(merged)

    rpc_result = await gateway.rpc(
        "review_document_extraction",
        {
            "p_family_id": family_id,
            "p_member_id": member_id,
            "p_document_id": document_key,
            "p_lab_results": lab_payload,
            "p_medications": med_payload,
            "p_confirm": bool(payload.confirm),
        },
    )
    if isinstance(rpc_result, list):
        rpc_result = rpc_result[0] if rpc_result else {}
    counts = rpc_result if isinstance(rpc_result, dict) else {}

    refreshed = await gateway.select("documents", columns="*", eq={"id": document_key}, limit=1)
    current_document = refreshed[0] if refreshed else document
    lab_rows, med_rows = await _document_rows(gateway, current_document)
    return ExtractionReviewResponse(
        document=DocumentOut.model_validate(current_document),
        lab_results=[LabResultOut.model_validate(row) for row in lab_rows],
        medications=[MedicationOut.model_validate(row) for row in med_rows],
        updated_lab_results=int(counts.get("lab_results", len(lab_payload)) or 0),
        updated_medications=int(counts.get("medications", len(med_payload)) or 0),
        confirmed=bool(counts.get("confirmed", payload.confirm)),
        all_confirmed=_all_confirmed(lab_rows, med_rows),
    )


@family_router.get("/{family_id}/members/{member_id}/documents", response_model=list[DocumentOut])
async def list_member_documents(
    family_id: UUID,
    member_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> list[DocumentOut]:
    """List documents for one family member (newest first)."""
    await require_family_role(gateway, user, str(family_id))
    member_rows = await gateway.select(
        "family_members",
        columns="id",
        eq={"id": str(member_id), "family_id": str(family_id)},
        limit=1,
    )
    if not member_rows:
        raise NotFoundError("Family member not found.")
    rows = await gateway.select(
        "documents",
        columns="*",
        eq={"family_id": str(family_id), "member_id": str(member_id)},
        order="created_at.desc",
    )
    return [DocumentOut.model_validate(row) for row in rows]
