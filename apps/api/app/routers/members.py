"""Family member CRUD routes. Viewers get read-only access."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from ..deps import (
    AuthUser,
    get_current_user,
    get_supabase,
    require_family_role,
)
from ..errors import NotFoundError
from ..schemas import MemberCreate, MemberOut, MemberUpdate
from ..services.plans import enforce_member_limit
from ..supabase import SupabaseGateway

router = APIRouter(prefix="/families", tags=["members"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]


async def _require_member(gateway: SupabaseGateway, family_id: str, member_id: str) -> dict:
    rows = await gateway.select(
        "family_members",
        columns="*",
        eq={"id": member_id, "family_id": family_id},
        limit=1,
    )
    if not rows:
        raise NotFoundError("Family member not found.")
    return rows[0]


@router.get("/{family_id}/members", response_model=list[MemberOut])
async def list_members(
    family_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> list[MemberOut]:
    await require_family_role(gateway, user, str(family_id))
    rows = await gateway.select(
        "family_members",
        columns="*",
        eq={"family_id": str(family_id)},
        order="display_name.asc",
    )
    return [MemberOut.model_validate(row) for row in rows]


@router.post(
    "/{family_id}/members",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_member(
    family_id: UUID,
    payload: MemberCreate,
    user: CurrentUser,
    gateway: Gateway,
) -> MemberOut:
    await require_family_role(gateway, user, str(family_id), write=True)
    await enforce_member_limit(gateway, str(family_id))
    row = payload.model_dump(mode="json")
    row["family_id"] = str(family_id)
    inserted = await gateway.insert("family_members", row)
    if not inserted:
        raise NotFoundError("The family member could not be created.")
    return MemberOut.model_validate(inserted[0])


@router.get("/{family_id}/members/{member_id}", response_model=MemberOut)
async def get_member(
    family_id: UUID,
    member_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> MemberOut:
    await require_family_role(gateway, user, str(family_id))
    row = await _require_member(gateway, str(family_id), str(member_id))
    return MemberOut.model_validate(row)


@router.patch("/{family_id}/members/{member_id}", response_model=MemberOut)
async def update_member(
    family_id: UUID,
    member_id: UUID,
    payload: MemberUpdate,
    user: CurrentUser,
    gateway: Gateway,
) -> MemberOut:
    await require_family_role(gateway, user, str(family_id), write=True)
    await _require_member(gateway, str(family_id), str(member_id))
    patch = payload.model_dump(exclude_unset=True, mode="json")
    updated = await gateway.update(
        "family_members",
        patch,
        eq={"id": str(member_id), "family_id": str(family_id)},
    )
    if not updated:
        raise NotFoundError("Family member not found.")
    return MemberOut.model_validate(updated[0])


@router.delete("/{family_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_member(
    family_id: UUID,
    member_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> Response:
    await require_family_role(gateway, user, str(family_id), write=True)
    deleted = await gateway.delete(
        "family_members",
        eq={"id": str(member_id), "family_id": str(family_id)},
    )
    if not deleted:
        raise NotFoundError("Family member not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
