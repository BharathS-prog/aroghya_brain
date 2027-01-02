"""Family CRUD routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status

from ..deps import (
    AuthUser,
    get_current_user,
    get_supabase,
    require_family_role,
)
from ..errors import NotFoundError, StorageError
from ..schemas import FamilyCreate, FamilyOut, FamilyUpdate
from ..services.provisioning import provision_default_family
from ..services.storage import StorageService
from ..supabase import SupabaseGateway

router = APIRouter(prefix="/families", tags=["families"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]


async def _list_user_families(gateway: SupabaseGateway, user: AuthUser) -> list[FamilyOut]:
    memberships = await gateway.select(
        "family_users",
        columns="family_id,role",
        eq={"user_id": user.id},
    )
    roles = {
        str(row["family_id"]): str(row.get("role") or "viewer")
        for row in memberships
        if row.get("family_id")
    }
    if not roles:
        # Fallback for a family created before family_users existed.
        owned = await gateway.select(
            "families",
            columns="*",
            eq={"created_by": user.id},
            order="name.asc",
        )
        return [FamilyOut.model_validate({**row, "role": "owner"}) for row in owned]

    families = await gateway.select(
        "families",
        columns="*",
        in_={"id": list(roles)},
        order="name.asc",
    )
    result: list[FamilyOut] = []
    for row in families:
        role = roles.get(str(row["id"]))
        if role is not None:
            result.append(FamilyOut.model_validate({**row, "role": role}))
    return result


@router.get("", response_model=list[FamilyOut])
async def list_families(user: CurrentUser, gateway: Gateway) -> list[FamilyOut]:
    result = await _list_user_families(gateway, user)
    if result:
        return result
    # First load for a new account: create the default family and self member.
    created = await provision_default_family(gateway, user.id, user.email)
    if created is None:
        return result
    return await _list_user_families(gateway, user)


@router.post("", response_model=FamilyOut, status_code=status.HTTP_201_CREATED)
async def create_family(
    payload: FamilyCreate,
    user: CurrentUser,
    gateway: Gateway,
) -> FamilyOut:
    inserted = await gateway.insert(
        "families",
        {
            "name": payload.name,
            "primary_language": payload.primary_language,
            "created_by": user.id,
        },
    )
    if not inserted:
        raise NotFoundError("The family could not be created.")
    family = inserted[0]
    try:
        await gateway.insert(
            "family_users",
            {
                "family_id": family["id"],
                "user_id": user.id,
                "role": "owner",
            },
        )
    except Exception:
        try:
            await gateway.delete("families", eq={"id": family["id"]})
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass
        raise
    return FamilyOut.model_validate({**family, "role": "owner"})


@router.get("/{family_id}", response_model=FamilyOut)
async def get_family(
    family_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> FamilyOut:
    role = await require_family_role(gateway, user, str(family_id))
    rows = await gateway.select("families", columns="*", eq={"id": str(family_id)}, limit=1)
    if not rows:
        raise NotFoundError("Family not found.")
    return FamilyOut.model_validate({**rows[0], "role": role})


@router.patch("/{family_id}", response_model=FamilyOut)
async def update_family(
    family_id: UUID,
    payload: FamilyUpdate,
    user: CurrentUser,
    gateway: Gateway,
) -> FamilyOut:
    role = await require_family_role(gateway, user, str(family_id), owner=True)
    patch = payload.model_dump(exclude_unset=True, mode="json")
    updated = await gateway.update("families", patch, eq={"id": str(family_id)})
    if not updated:
        raise NotFoundError("Family not found.")
    return FamilyOut.model_validate({**updated[0], "role": role})


@router.delete("/{family_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_family(
    family_id: UUID,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> Response:
    await require_family_role(gateway, user, str(family_id), owner=True)
    settings = request.app.state.settings
    documents = await gateway.select(
        "documents",
        columns="source_file_path",
        eq={"family_id": str(family_id)},
    )
    storage = StorageService(gateway, settings.documents_bucket, settings.effective_signed_url_ttl)
    for path in (str(row.get("source_file_path") or "") for row in documents):
        if path and not await storage.delete(path):
            raise StorageError("Stored files could not be deleted. Try again.")
    deleted = await gateway.delete("families", eq={"id": str(family_id)})
    if not deleted:
        raise NotFoundError("Family not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
