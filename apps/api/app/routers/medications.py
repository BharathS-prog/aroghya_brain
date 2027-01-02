"""Member medicine list routes: add, edit, stop/start and delete.

Medicines are stored in the existing ``medications`` table. Every safety check
runs against the latest rows, so changes show up in the Medicine Safety page.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from ..deps import AuthUser, get_current_user, get_supabase, require_family_role
from ..errors import NotFoundError
from ..schemas import MedicationCreate, MedicationOut, MedicationUpdate
from ..supabase import SupabaseGateway

router = APIRouter(prefix="/families", tags=["medications"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]


async def _require_member(gateway: SupabaseGateway, family_id: str, member_id: str) -> dict:
    rows = await gateway.select(
        "family_members",
        columns="id",
        eq={"id": member_id, "family_id": family_id},
        limit=1,
    )
    if not rows:
        raise NotFoundError("Family member not found.")
    return rows[0]


async def _require_medicine(
    gateway: SupabaseGateway, family_id: str, member_id: str, medication_id: str
) -> dict:
    rows = await gateway.select(
        "medications",
        columns="*",
        eq={"id": medication_id, "family_id": family_id, "member_id": member_id},
        limit=1,
    )
    if not rows:
        raise NotFoundError("Medicine not found.")
    return rows[0]


@router.get(
    "/{family_id}/members/{member_id}/medications",
    response_model=list[MedicationOut],
)
async def list_member_medications(
    family_id: UUID,
    member_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> list[MedicationOut]:
    await require_family_role(gateway, user, str(family_id))
    await _require_member(gateway, str(family_id), str(member_id))
    rows = await gateway.select(
        "medications",
        columns="*",
        eq={"family_id": str(family_id), "member_id": str(member_id)},
        order="created_at.asc",
    )
    return [MedicationOut.model_validate(row) for row in rows]


@router.post(
    "/{family_id}/members/{member_id}/medications",
    response_model=MedicationOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_member_medication(
    family_id: UUID,
    member_id: UUID,
    payload: MedicationCreate,
    user: CurrentUser,
    gateway: Gateway,
) -> MedicationOut:
    await require_family_role(gateway, user, str(family_id), write=True)
    await _require_member(gateway, str(family_id), str(member_id))
    row = payload.model_dump(mode="json")
    row["family_id"] = str(family_id)
    row["member_id"] = str(member_id)
    row["confirmed_by_user"] = True
    inserted = await gateway.insert("medications", row)
    if not inserted:
        raise NotFoundError("The medicine could not be added.")
    return MedicationOut.model_validate(inserted[0])


@router.patch(
    "/{family_id}/members/{member_id}/medications/{medication_id}",
    response_model=MedicationOut,
)
async def update_member_medication(
    family_id: UUID,
    member_id: UUID,
    medication_id: UUID,
    payload: MedicationUpdate,
    user: CurrentUser,
    gateway: Gateway,
) -> MedicationOut:
    await require_family_role(gateway, user, str(family_id), write=True)
    await _require_member(gateway, str(family_id), str(member_id))
    await _require_medicine(gateway, str(family_id), str(member_id), str(medication_id))
    patch = payload.model_dump(exclude_unset=True, mode="json")
    updated = await gateway.update(
        "medications",
        patch,
        eq={
            "id": str(medication_id),
            "family_id": str(family_id),
            "member_id": str(member_id),
        },
    )
    if not updated:
        raise NotFoundError("Medicine not found.")
    return MedicationOut.model_validate(updated[0])


@router.delete(
    "/{family_id}/members/{member_id}/medications/{medication_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_member_medication(
    family_id: UUID,
    member_id: UUID,
    medication_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> Response:
    await require_family_role(gateway, user, str(family_id), write=True)
    await _require_member(gateway, str(family_id), str(member_id))
    deleted = await gateway.delete(
        "medications",
        eq={
            "id": str(medication_id),
            "family_id": str(family_id),
            "member_id": str(member_id),
        },
    )
    if not deleted:
        raise NotFoundError("Medicine not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
