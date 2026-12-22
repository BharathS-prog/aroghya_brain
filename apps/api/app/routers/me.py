"""Signed-in user routes for Phase 6: data export and account deletion."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from ..config import Settings
from ..deps import (
    AuthAdmin,
    AuthUser,
    get_auth_admin,
    get_current_user,
    get_supabase,
)
from ..errors import ForbiddenError
from ..schemas import AccountDeleteResponse
from ..services.storage import StorageService
from ..supabase import SupabaseGateway

router = APIRouter(tags=["me"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]
AdminDelete = Annotated[AuthAdmin, Depends(get_auth_admin)]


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
                "emergency_links": emergency_links,
                "emergency_access_logs": access_logs,
            }
        )
    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "user": {"id": user.id, "email": user.email},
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

    Owned families are deleted (their rows cascade) together with their stored
    files. For other families the user's membership row is removed and any
    family_members link to the user is cleared. The Auth user is deleted last
    with the service role key.
    """
    families = await _user_families(gateway, user.id)
    owned_ids = {
        str(family["id"])
        for family in families
        if family.get("role") == "owner" or family.get("created_by") == user.id
    }
    settings: Settings = request.app.state.settings
    storage = StorageService(gateway, settings.documents_bucket, settings.signed_url_ttl_seconds)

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
            if str(family.get("created_by") or "") != user.id:
                raise ForbiddenError("Only the family creator can delete this family.")
            # Delete files first: the storage policy needs the caller to still
            # be a family member, which the family cascade removes.
            for path in stored_paths.get(family_id, []):
                await storage.delete(path)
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

    await admin_delete(user.id)
    return AccountDeleteResponse(
        deleted=True,
        user_id=user.id,
        deleted_families=deleted_families,
        removed_memberships=removed_memberships,
        auth_user_deleted=True,
    )
