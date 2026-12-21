"""Phase 5 routes: lab trends, care plan, emergency summary and public link."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse

from ..agents.care_action import CareActionAgent
from ..agents.state import (
    CarePlanOutput,
    CarePlanResponse,
    EmergencyRevokeResponse,
    EmergencySummary,
    EmergencySummaryCreateResponse,
    TrendRiskOutput,
    TrendRiskResponse,
)
from ..agents.trend_risk import TrendRiskAgent
from ..config import Settings
from ..deps import (
    AuthUser,
    get_current_user,
    get_public_gateway,
    get_supabase,
    require_family_role,
)
from ..errors import NotFoundError
from ..schemas import CarePlanRequest, ReminderOut
from ..services.embeddings import LocalEmbeddings
from ..services.emergency_summary import (
    EmergencySummaryService,
    render_emergency_summary_html,
)
from ..services.rag import RAGService
from ..services.reminders import ReminderService
from ..supabase import SupabaseGateway

router = APIRouter(prefix="/families", tags=["care"])
public_router = APIRouter(prefix="/public", tags=["emergency"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]
PublicGateway = Annotated[SupabaseGateway, Depends(get_public_gateway)]


def _dedupe(items: list[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        if item and item not in result:
            result.append(item)
    return result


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


async def _member_labs(gateway: SupabaseGateway, family_id: str, member_id: str) -> list[dict]:
    return await gateway.select(
        "lab_results",
        columns="*",
        eq={"family_id": family_id, "member_id": member_id},
        order="measured_at.asc",
    )


async def _member_medications(
    gateway: SupabaseGateway, family_id: str, member_id: str
) -> list[dict]:
    return await gateway.select(
        "medications",
        columns="*",
        eq={"family_id": family_id, "member_id": member_id, "is_active": True},
    )


def _rag_service(request: Request, gateway: SupabaseGateway, settings: Settings) -> RAGService:
    embeddings = getattr(request.app.state, "embeddings", None)
    if embeddings is None:
        embeddings = LocalEmbeddings(settings)
    return RAGService(
        gateway,
        embeddings,
        top_k=settings.rag_top_k,
        similarity_threshold=settings.rag_similarity_threshold,
    )


@router.get("/{family_id}/members/{member_id}/trends", response_model=TrendRiskResponse)
async def get_member_trends(
    family_id: UUID,
    member_id: UUID,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> TrendRiskResponse:
    """Return deterministic lab trends with age and gender range flags."""
    await require_family_role(gateway, user, str(family_id))
    member = await _require_member(gateway, str(family_id), str(member_id))
    lab_rows = await _member_labs(gateway, str(family_id), str(member_id))
    llm_router = getattr(request.app.state, "llm_router", None)
    result = await TrendRiskAgent(router=llm_router).analyze(
        member=member,
        lab_results=lab_rows,
        family_id=str(family_id),
        today=date.today(),
    )
    output = result.output or TrendRiskOutput(
        family_id=str(family_id),
        member_id=str(member_id),
        member_name=str(member.get("display_name") or "Family member"),
    )
    return TrendRiskResponse(
        **output.model_dump(),
        degraded_agents=result.degraded_agents,
        errors=result.errors,
    )


@router.post("/{family_id}/members/{member_id}/care-plan", response_model=CarePlanResponse)
async def create_member_care_plan(
    family_id: UUID,
    member_id: UUID,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
    payload: CarePlanRequest | None = None,
) -> CarePlanResponse:
    """Build an English or Tamil care plan and create medicine reminders."""
    await require_family_role(gateway, user, str(family_id), write=True)
    settings: Settings = request.app.state.settings
    member = await _require_member(gateway, str(family_id), str(member_id))
    lab_rows = await _member_labs(gateway, str(family_id), str(member_id))
    medications = await _member_medications(gateway, str(family_id), str(member_id))
    llm_router = getattr(request.app.state, "llm_router", None)
    trend_result = await TrendRiskAgent(router=llm_router).analyze(
        member=member,
        lab_results=lab_rows,
        family_id=str(family_id),
        today=date.today(),
    )
    trends = trend_result.output.trends if trend_result.output else []
    rag = _rag_service(request, gateway, settings)
    language = payload.language if payload is not None else None
    plan_result = await CareActionAgent(rag=rag).analyze(
        member=member,
        lab_results=lab_rows,
        medications=medications,
        family_id=str(family_id),
        language=language,
        trends=trends,
        today=date.today(),
    )
    output = plan_result.output or CarePlanOutput(
        family_id=str(family_id),
        member_id=str(member_id),
        member_name=str(member.get("display_name") or "Family member"),
    )
    if payload is None or payload.create_reminders:
        reminders = await ReminderService(gateway).create_from_medicines(
            family_id=str(family_id),
            member_id=str(member_id),
            member_name=output.member_name,
            medicines=medications,
            language=output.language,
            created_by=user.id,
            today=date.today(),
        )
        output.medicine_reminders = reminders
    return CarePlanResponse(
        **output.model_dump(),
        degraded_agents=_dedupe([*trend_result.degraded_agents, *plan_result.degraded_agents]),
        errors=_dedupe([*trend_result.errors, *plan_result.errors]),
    )


@router.get("/{family_id}/members/{member_id}/reminders", response_model=list[ReminderOut])
async def list_member_reminders(
    family_id: UUID,
    member_id: UUID,
    user: CurrentUser,
    gateway: Gateway,
) -> list[ReminderOut]:
    """List reminder rows for one member (read-only)."""
    await require_family_role(gateway, user, str(family_id))
    await _require_member(gateway, str(family_id), str(member_id))
    rows = await gateway.select(
        "reminders",
        columns="*",
        eq={"family_id": str(family_id), "member_id": str(member_id)},
        order="created_at.asc",
    )
    return [ReminderOut.model_validate(row) for row in rows]


@router.post(
    "/{family_id}/members/{member_id}/emergency-summary",
    response_model=EmergencySummaryCreateResponse,
    status_code=201,
)
async def create_emergency_summary(
    family_id: UUID,
    member_id: UUID,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
    ttl_hours: Annotated[int | None, Query(ge=1, le=720)] = None,
) -> EmergencySummaryCreateResponse:
    """Create a one-page emergency summary with a QR code and expiring link.

    Only a family owner can create a link, matching the owner-only RLS
    policy on ``emergency_share_links``.
    """
    await require_family_role(gateway, user, str(family_id), owner=True)
    member = await _require_member(gateway, str(family_id), str(member_id))
    medications = await _member_medications(gateway, str(family_id), str(member_id))
    service = EmergencySummaryService(gateway, request.app.state.settings)
    return await service.create_link(
        family_id=str(family_id),
        member_id=str(member_id),
        member=member,
        medications=medications,
        created_by=user.id,
        ttl_hours=ttl_hours,
    )


@router.delete(
    "/{family_id}/members/{member_id}/emergency-summary",
    response_model=EmergencyRevokeResponse,
)
async def revoke_emergency_summary(
    family_id: UUID,
    member_id: UUID,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> EmergencyRevokeResponse:
    """Owner-only revoke of every active emergency link for one member."""
    await require_family_role(gateway, user, str(family_id), owner=True)
    await _require_member(gateway, str(family_id), str(member_id))
    service = EmergencySummaryService(gateway, request.app.state.settings)
    result = await service.revoke_links(family_id=str(family_id), member_id=str(member_id))
    if result is None:
        raise NotFoundError("No active emergency link found for this member.")
    return result


@public_router.get("/emergency/{token}", response_model=EmergencySummary)
async def get_public_emergency_summary(
    token: str,
    request: Request,
    public_gateway: PublicGateway,
    format: Literal["auto", "json", "html"] = "auto",
) -> EmergencySummary | HTMLResponse:
    """Read-only public summary. Every access is logged by the SQL function."""
    settings: Settings = request.app.state.settings
    service = EmergencySummaryService(None, settings)
    ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    summary = await service.fetch_public_summary(
        public_gateway, token, ip=ip, user_agent=user_agent
    )
    if summary is None:
        raise NotFoundError("This emergency link is invalid or has expired.")
    wants_html = format == "html" or (
        format == "auto" and "text/html" in request.headers.get("accept", "").lower()
    )
    if wants_html:
        return HTMLResponse(render_emergency_summary_html(summary))
    return summary
