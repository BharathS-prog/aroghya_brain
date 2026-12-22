"""Signed-in user routes: consents, data export and account deletion."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status

from ..config import Settings
from ..deps import (
    AuthAdmin,
    AuthUser,
    get_auth_admin,
    get_current_user,
    get_supabase,
)
from ..errors import ForbiddenError, StorageError, ValidationAppError
from ..schemas import (
    AccountDeleteResponse,
    ConsentGrantRequest,
    ConsentOut,
    ConsentStatusOut,
    ConsentWithdrawResponse,
)
from ..services.storage import StorageService
from ..supabase import SupabaseGateway

router = APIRouter(tags=["me"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]
AdminDelete = Annotated[AuthAdmin, Depends(get_auth_admin)]


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


async def _user_families(gateway: SupabaseGateway, user_id: str) -> list[dict[str, Any]]:
    """Families the user can access, each with the user's role."""
    memberships = await gateway.select(
        "family_users",
        columns="family_id,role",
        eq={"user_id": user_id},
    )
    roles = {
        str(row["family_id"]): str(row.get("role") or "viewer")
        for row in memberships
        if row.get("family_id")
    }
    if roles:
        families = await gateway.select(
            "families",
            columns="*",
            in_={"id": list(roles)},
            order="name.asc",
        )
        return [{**row, "role": roles.get(str(row.get("id")), "viewer")} for row in families]
    owned = await gateway.select(
        "families",
        columns="*",
        eq={"created_by": user_id},
        order="name.asc",
    )
    return [{**row, "role": "owner"} for row in owned]


async def _consent_rows(gateway: SupabaseGateway, user_id: str) -> list[dict[str, Any]]:
    rows = await gateway.select(
        "consents",
        columns="*",
        eq={"user_id": user_id},
        order="created_at.desc",
    )
    return sorted(rows, key=lambda row: str(row.get("created_at") or ""), reverse=True)


# ---------------------------------------------------------------------------
# DPDP consents: read status, grant a notice version, withdraw
# ---------------------------------------------------------------------------
@router.get("/me/consents", response_model=ConsentStatusOut)
async def get_my_consents(
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> ConsentStatusOut:
    settings: Settings = request.app.state.settings
    rows = await _consent_rows(gateway, user.id)
    latest = ConsentOut.model_validate(rows[0]) if rows else None
    active = bool(
        latest is not None
        and latest.granted
        and latest.withdrawn_at is None
        and latest.notice_version == settings.consent_notice_version
    )
    return ConsentStatusOut(
        notice_version=settings.consent_notice_version,
        active=active,
        latest=latest,
        history=[ConsentOut.model_validate(row) for row in rows],
    )


@router.post("/me/consents", response_model=ConsentOut, status_code=status.HTTP_201_CREATED)
async def grant_my_consent(
    payload: ConsentGrantRequest,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> ConsentOut:
    settings: Settings = request.app.state.settings
    if payload.notice_version != settings.consent_notice_version:
        raise ValidationAppError(
            "The consent notice has changed. Reload the notice and try again.",
            details={"current_notice_version": settings.consent_notice_version},
        )
    now = _now_iso()
    # A new grant supersedes any older active consent row.
    await gateway.update(
        "consents",
        {"withdrawn_at": now},
        eq={"user_id": user.id, "withdrawn_at": None},
    )
    inserted = await gateway.insert(
        "consents",
        {
            "user_id": user.id,
            "notice_version": payload.notice_version,
            "purpose": payload.purpose,
            "granted": True,
            "granted_at": now,
            "withdrawn_at": None,
        },
    )
    if not inserted:
        raise ValidationAppError("The consent could not be recorded.")
    return ConsentOut.model_validate(inserted[0])


@router.delete("/me/consents", response_model=ConsentWithdrawResponse)
async def withdraw_my_consent(
    user: CurrentUser,
    gateway: Gateway,
) -> ConsentWithdrawResponse:
    now = _now_iso()
    updated = await gateway.update(
        "consents",
        {"withdrawn_at": now},
        eq={"user_id": user.id, "withdrawn_at": None},
    )
    return ConsentWithdrawResponse(
        withdrawn=bool(updated),
        withdrawn_count=len(updated),
        withdrawn_at=now if updated else None,
    )


# ---------------------------------------------------------------------------
# Data export (portability) and account deletion (erasure)
# ---------------------------------------------------------------------------
@router.get("/me/export")
async def export_my_data(user: CurrentUser, gateway: Gateway) -> dict[str, Any]:
    """Export the signed-in user's family health data as one JSON document."""
    families = await _user_families(gateway, user.id)
    exported_families: list[dict[str, Any]] = []
    for family in families:
        family_id = str(family["id"])
        members = await gateway.select(
            "family_members",
            columns="*",
            eq={"family_id": family_id},
            order="display_name.asc",
        )
        scope = {"family_id": family_id}
        documents = await gateway.select("documents", columns="*", eq=scope, order="created_at.asc")
        lab_results = await gateway.select("lab_results", columns="*", eq=scope)
        medications = await gateway.select("medications", columns="*", eq=scope)
        reminders = await gateway.select("reminders", columns="*", eq=scope)
        vitals = await gateway.select("vitals", columns="*", eq=scope)
        memories = await gateway.select(
            "memory_embeddings",
            columns="id,member_id,source_type,source_id,content,metadata,created_at",
            eq=scope,
        )
        emergency_links = await gateway.select(
            "emergency_share_links",
            columns="id,family_id,member_id,expires_at,revoked_at,created_at",
            eq=scope,
        )
        access_logs = await gateway.select(
            "emergency_access_logs",
            columns="id,link_id,accessed_at,user_agent",
            eq=scope,
        )
        exported_families.append(
            {
                "family": family,
                "members": members,
                "documents": documents,
                "lab_results": lab_results,
                "medications": medications,
                "reminders": reminders,
                "vitals": vitals,
                "memories": memories,
                "emergency_links": emergency_links,
                "emergency_access_logs": access_logs,
            }
        )
    consents = await _consent_rows(gateway, user.id)
    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "user": {"id": user.id, "email": user.email},
        "consents": consents,
        "families": exported_families,
    }


@router.delete("/me", response_model=AccountDeleteResponse)
async def delete_my_data(
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
    admin_delete: AdminDelete,
) -> AccountDeleteResponse:
    """Delete the user's health data and the Supabase Auth account.

    Owned families are deleted (their rows, lab results, reminders, memories
    with embeddings, emergency links/logs and stored files). For other families
    the user's membership row is removed and any family_members link to the
    user is cleared. Consent records are deleted. The Auth user is deleted
    last with the service role key.
    """
    families = await _user_families(gateway, user.id)
    owned_ids = {
        str(family["id"])
        for family in families
        if family.get("role") == "owner" or family.get("created_by") == user.id
    }
    # Check every owned family before any change, so a refusal never leaves
    # files, rows or memberships half deleted.
    for family in families:
        if str(family["id"]) in owned_ids and str(family.get("created_by") or "") != user.id:
            raise ForbiddenError("Only the family creator can delete this family.")

    settings: Settings = request.app.state.settings
    storage = StorageService(gateway, settings.documents_bucket, settings.effective_signed_url_ttl)

    stored_paths: dict[str, list[str]] = {}
    for family_id in owned_ids:
        documents = await gateway.select(
            "documents",
            columns="source_file_path",
            eq={"family_id": family_id},
        )
        stored_paths[family_id] = [
            path for path in (str(row.get("source_file_path") or "") for row in documents) if path
        ]

    # Delete files first: the storage policy needs the caller to still be a
    # family member, which the family cascade removes. Abort before touching
    # rows if any file cannot be removed, so the user can retry safely.
    for paths in stored_paths.values():
        for path in paths:
            if not await storage.delete(path):
                raise StorageError("Stored files could not be deleted. Try again.")

    linked_members = await gateway.select(
        "family_members",
        columns="id,family_id",
        eq={"user_id": user.id},
    )
    for member in linked_members:
        if str(member.get("family_id")) not in owned_ids:
            await gateway.update(
                "family_members",
                {"user_id": None},
                eq={"id": str(member["id"])},
            )

    deleted_families = 0
    removed_memberships = 0
    for family in families:
        family_id = str(family["id"])
        if family_id in owned_ids:
            deleted = await gateway.delete("families", eq={"id": family_id})
            if not deleted:
                raise ForbiddenError("Only the family creator can delete this family.")
            deleted_families += len(deleted)
        else:
            removed = await gateway.delete(
                "family_users",
                eq={"family_id": family_id, "user_id": user.id},
            )
            removed_memberships += len(removed)

    # Erasure includes consent records and any remaining personal rows.
    await gateway.delete("consents", eq={"user_id": user.id})
    await admin_delete(user.id)
    return AccountDeleteResponse(
        deleted=True,
        user_id=user.id,
        deleted_families=deleted_families,
        removed_memberships=removed_memberships,
        auth_user_deleted=True,
    )
