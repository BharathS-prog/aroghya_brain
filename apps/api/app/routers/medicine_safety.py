"""Family and member medicine safety routes: interactions, conditions, labs and cost."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ..agents.clinical_review import (
    review_status,
    unreviewed_interaction_rules,
    unreviewed_kb_notes,
)
from ..agents.cost_saver import CostSaverAgent
from ..agents.medicine_safety import MedicineSafetyAgent
from ..agents.state import (
    CostSaverOutput,
    Finding,
    MedicineSafetyOutput,
    MedicineSafetyResponse,
    MemberSafetyResponse,
    OverallSafetyLevel,
)
from ..config import Settings
from ..deps import AuthUser, get_current_user, get_supabase, require_family_role
from ..errors import NotFoundError
from ..services.embeddings import LocalEmbeddings
from ..services.rag import RAGService
from ..supabase import SupabaseGateway

router = APIRouter(prefix="/families", tags=["medicine-safety"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]


def _dedupe(items: list[str]) -> list[str]:
    result: list[str] = []
    for item in items:
        if item and item not in result:
            result.append(item)
    return result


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


def _overall_level(findings: list[Finding]) -> OverallSafetyLevel:
    severities = {finding.severity for finding in findings}
    if severities & {"high", "critical"}:
        return "high_risk"
    if severities & {"moderate", "low", "info"}:
        return "caution"
    return "safe"


@router.get("/{family_id}/medicine-safety", response_model=MedicineSafetyResponse)
async def get_family_medicine_safety(
    family_id: UUID,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> MedicineSafetyResponse:
    """Return the member x medicine safety matrix and approximate cost savings."""
    await require_family_role(gateway, user, str(family_id))
    settings: Settings = request.app.state.settings
    safety_agent = MedicineSafetyAgent(rag=_rag_service(request, gateway, settings))
    members, medications, lab_results = await safety_agent.load_family(gateway, str(family_id))
    safety_result = await safety_agent.analyze(
        members=members,
        medications=medications,
        lab_results=lab_results,
        family_id=str(family_id),
    )
    safety_output = safety_result.output or MedicineSafetyOutput(family_id=str(family_id))

    cost_result = await CostSaverAgent().analyze(members=members, medications=medications)
    cost_output = cost_result.output or CostSaverOutput()

    has_citations = any(finding.citations for finding in safety_output.findings) or any(
        medicine.citations
        for member_matrix in safety_output.interaction_matrix
        for medicine in member_matrix.medicines
    )
    unreviewed: list[str] = []
    if safety_output.findings:
        unreviewed.extend(unreviewed_interaction_rules())
    if has_citations:
        unreviewed.extend(unreviewed_kb_notes())
    unreviewed_items, review_notice = review_status(unreviewed)

    return MedicineSafetyResponse(
        family_id=str(family_id),
        findings=safety_output.findings,
        interaction_matrix=safety_output.interaction_matrix,
        cost_savings=cost_output.suggestions,
        total_potential_saving_approx_inr=cost_output.total_potential_saving_approx_inr,
        prices_approximate=True,
        price_note=cost_output.price_note,
        degraded_agents=_dedupe([*safety_result.degraded_agents, *cost_result.degraded_agents]),
        errors=_dedupe([*safety_result.errors, *cost_result.errors]),
        unreviewed_items=unreviewed_items,
        review_notice=review_notice,
    )


async def _member_safety(
    *,
    request: Request,
    gateway: Gateway,
    family_id: str,
    member_id: str,
) -> MemberSafetyResponse:
    settings: Settings = request.app.state.settings
    member = await _require_member(gateway, family_id, member_id)
    medications = await gateway.select(
        "medications",
        columns="*",
        eq={"family_id": family_id, "member_id": member_id},
        order="created_at.asc",
    )
    lab_results = await gateway.select(
        "lab_results",
        columns="*",
        eq={"family_id": family_id, "member_id": member_id},
    )
    safety_agent = MedicineSafetyAgent(rag=_rag_service(request, gateway, settings))
    result = await safety_agent.analyze(
        members=[member],
        medications=medications,
        lab_results=lab_results,
        family_id=family_id,
    )
    output = result.output or MedicineSafetyOutput(family_id=family_id)
    findings = output.findings
    unreviewed: list[str] = []
    if any(
        finding.category in {"drug_interaction", "condition_caution", "elder_caution"}
        for finding in findings
    ):
        unreviewed.extend(unreviewed_interaction_rules())
    if any(finding.citations for finding in findings):
        unreviewed.extend(unreviewed_kb_notes())
    unreviewed_items, review_notice = review_status(unreviewed)
    active_count = sum(
        1
        for row in medications
        if str(row.get("is_active", True)).strip().lower() not in {"false", "0", "no", "inactive"}
    )
    return MemberSafetyResponse(
        family_id=family_id,
        member_id=member_id,
        member_name=str(member.get("display_name") or "Family member"),
        overall_level=_overall_level(findings),
        findings=findings,
        active_medicine_count=active_count,
        total_medicine_count=len(medications),
        degraded_agents=result.degraded_agents,
        errors=result.errors,
        unreviewed_items=unreviewed_items,
        review_notice=review_notice,
    )


@router.get(
    "/{family_id}/members/{member_id}/medicine-safety",
    response_model=MemberSafetyResponse,
)
async def get_member_medicine_safety(
    family_id: UUID,
    member_id: UUID,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> MemberSafetyResponse:
    """Safety check for one family member using their medicines and latest labs."""
    await require_family_role(gateway, user, str(family_id))
    return await _member_safety(
        request=request,
        gateway=gateway,
        family_id=str(family_id),
        member_id=str(member_id),
    )


@router.post(
    "/{family_id}/members/{member_id}/medicine-safety",
    response_model=MemberSafetyResponse,
)
async def run_member_medicine_safety(
    family_id: UUID,
    member_id: UUID,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> MemberSafetyResponse:
    """Run the safety check again for one family member."""
    await require_family_role(gateway, user, str(family_id))
    return await _member_safety(
        request=request,
        gateway=gateway,
        family_id=str(family_id),
        member_id=str(member_id),
    )
