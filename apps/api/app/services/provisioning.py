"""Auto-provision a default family and self member for a new account."""

from __future__ import annotations

from typing import Any

from ..supabase import SupabaseGateway

DEFAULT_FAMILY_NAME = "My Health"
DEFAULT_MEMBER_NAME = "Me"


def display_name_from_email(email: str | None) -> str:
    """Use the email prefix as the member name, or 'Me' when it is empty."""
    if not email:
        return DEFAULT_MEMBER_NAME
    prefix = email.split("@", 1)[0].strip()
    if not prefix:
        return DEFAULT_MEMBER_NAME
    return prefix[:120]


async def provision_default_family(
    gateway: SupabaseGateway,
    user_id: str,
    email: str | None,
) -> dict[str, Any] | None:
    """Create one default family and self member when the user has none.

    Returns the created family row, or None when the user already has access
    to a family. Raises on database errors so the caller can decide.
    """
    memberships = await gateway.select(
        "family_users",
        columns="family_id",
        eq={"user_id": user_id},
        limit=1,
    )
    if memberships:
        return None
    owned = await gateway.select(
        "families",
        columns="id",
        eq={"created_by": user_id},
        limit=1,
    )
    if owned:
        return None

    inserted = await gateway.insert(
        "families",
        {
            "name": DEFAULT_FAMILY_NAME,
            "primary_language": "en",
            "created_by": user_id,
        },
    )
    if not inserted:
        return None
    family = inserted[0]
    family_id = str(family["id"])
    try:
        await gateway.insert(
            "family_users",
            {"family_id": family_id, "user_id": user_id, "role": "owner"},
        )
        linked_members = await gateway.select(
            "family_members",
            columns="id",
            eq={"user_id": user_id},
            limit=1,
        )
        if not linked_members:
            await gateway.insert(
                "family_members",
                {
                    "family_id": family_id,
                    "user_id": user_id,
                    "display_name": display_name_from_email(email),
                    "relation": "self",
                    "preferred_language": "en",
                },
            )
    except Exception:
        try:
            await gateway.delete("families", eq={"id": family_id})
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass
        raise
    return family
