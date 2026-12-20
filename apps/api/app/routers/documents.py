"""Document upload with SHA-256 idempotency and background OCR."""

from __future__ import annotations

import hashlib
import logging
from datetime import date
from pathlib import PurePath
from typing import Annotated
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
    ValidationAppError,
)
from ..llm.router import LLMRouter
from ..rate_limit import get_upload_rate_limit, limiter
from ..schemas import (
    DocType,
    DocumentOut,
    Language,
    SignedUrlResponse,
)
from ..services.documents import process_document_ocr, resolve_upload_type
from ..services.extraction import ExtractionService
from ..services.storage import StorageService
from ..supabase import SupabaseGateway

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]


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
    member_rows = await gateway.select(
        "family_members",
        columns="id",
        eq={"id": str(member_id), "family_id": str(family_id)},
        limit=1,
    )
    if not member_rows:
        raise NotFoundError("Family member not found.")

    digest = hashlib.sha256(data).hexdigest()
    existing = await _find_duplicate(gateway, str(member_id), digest)
    if existing is not None:
        raise DuplicateDocumentError(details={"document": existing})

    storage = StorageService(
        gateway,
        settings.documents_bucket,
        settings.signed_url_ttl_seconds,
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
        settings.signed_url_ttl_seconds,
    )
    url = await storage.signed_url(source_file_path)
    return SignedUrlResponse(url=url, expires_in=settings.signed_url_ttl_seconds)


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

    router: LLMRouter | None = getattr(request.app.state, "llm_router", None)
    service = ExtractionService(settings, router or LLMRouter(settings), gateway)
    return await service.extract_document(document, members[0])
