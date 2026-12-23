"""Pilot plans, profile helpers and usage limits."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..errors import PlanLimitError

DEFAULT_PLANS: dict[str, dict[str, Any]] = {
    "free_pilot": {
        "code": "free_pilot",
        "name": "Free pilot",
        "price_inr": 0,
        "billing_period": "pilot",
        "max_members": 5,
        "max_uploads_per_month": 20,
        "is_active": True,
    },
    "family_monthly": {
        "code": "family_monthly",
        "name": "Family monthly",
        "price_inr": 299,
        "billing_period": "monthly",
        "max_members": 10,
        "max_uploads_per_month": 200,
        "is_active": True,
    },
    "family_yearly": {
        "code": "family_yearly",
        "name": "Family yearly",
        "price_inr": 2999,
        "billing_period": "yearly",
        "max_members": 10,
        "max_uploads_per_month": 200,
        "is_active": True,
    },
}


def plan_defaults(code: str | None) -> dict[str, Any]:
    return dict(DEFAULT_PLANS.get(code or "free_pilot", DEFAULT_PLANS["free_pilot"]))


def effective_plan_code(profile: dict[str, Any]) -> str:
    """Paid limits apply only after payment is active; otherwise use the free pilot."""
    plan_code = str(profile.get("plan_code") or "free_pilot")
    status = str(profile.get("plan_status") or "free_pilot")
    if plan_code != "free_pilot" and status != "active":
        return "free_pilot"
    return plan_code


async def list_plans(gateway: Any) -> list[dict[str, Any]]:
    rows = await gateway.select("plans", columns="*", eq={"is_active": True}, order="price_inr.asc")
    if not rows:
        return list(DEFAULT_PLANS.values())
    merged: list[dict[str, Any]] = []
    for row in rows:
        base = plan_defaults(str(row.get("code") or ""))
        base.update({key: value for key, value in row.items() if value is not None})
        merged.append(base)
    return merged


async def get_plan(gateway: Any, code: str | None) -> dict[str, Any]:
    clean = (code or "free_pilot").strip() or "free_pilot"
    rows = await gateway.select("plans", columns="*", eq={"code": clean}, limit=1)
    plan = plan_defaults(clean)
    if rows:
        plan.update({key: value for key, value in rows[0].items() if value is not None})
    return plan


async def get_profile(gateway: Any, user_id: str) -> dict[str, Any] | None:
    rows = await gateway.select("pilot_profiles", columns="*", eq={"user_id": user_id}, limit=1)
    return rows[0] if rows else None


async def month_upload_count(gateway: Any, user_id: str) -> int:
    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
    rows = await gateway.select("documents", columns="id,created_at", eq={"uploaded_by": user_id})
    count = 0
    for row in rows:
        created = str(row.get("created_at") or "")
        if not created or created >= month_start:
            count += 1
    return count


async def member_count(gateway: Any, family_id: str) -> int:
    rows = await gateway.select("family_members", columns="id", eq={"family_id": family_id})
    return len(rows)


async def enforce_member_limit(gateway: Any, family_id: str) -> None:
    """Enforce the plan of the family creator. No profile means legacy/demo."""
    families = await gateway.select("families", columns="created_by", eq={"id": family_id}, limit=1)
    if not families:
        return
    owner_id = families[0].get("created_by")
    if not owner_id:
        return
    profile = await get_profile(gateway, str(owner_id))
    if profile is None:
        return
    plan = await get_plan(gateway, effective_plan_code(profile))
    limit = int(plan.get("max_members") or 0)
    if limit <= 0:
        return
    current = await member_count(gateway, family_id)
    if current >= limit:
        raise PlanLimitError(
            f"Your plan allows up to {limit} family members. Upgrade to add more.",
            details={"limit": "members", "max": limit, "current": current},
        )


async def enforce_upload_limit(gateway: Any, user_id: str) -> None:
    """Enforce the monthly upload limit for an enrolled user."""
    profile = await get_profile(gateway, user_id)
    if profile is None:
        return
    plan = await get_plan(gateway, effective_plan_code(profile))
    limit = int(plan.get("max_uploads_per_month") or 0)
    if limit <= 0:
        return
    current = await month_upload_count(gateway, user_id)
    if current >= limit:
        raise PlanLimitError(
            f"Your plan allows up to {limit} uploads per month. Upgrade to upload more.",
            details={"limit": "uploads_per_month", "max": limit, "current": current},
        )
