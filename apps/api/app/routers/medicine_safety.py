"""Family medicine safety route: interaction matrix and cost-saving suggestions."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ..agents.cost_saver import CostSaverAgent
from ..agents.medicine_safety import MedicineSafetyAgent
from ..agents.state import (
    CostSaverOutput,
    MedicineSafetyOutput,
    MedicineSafetyResponse,
)
from ..config import Settings
from ..deps import AuthUser, get_current_user, get_supabase, require_family_role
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
    embeddings = getattr(request.app.state, "embeddings", None)
    if embeddings is None:
        embeddings = LocalEmbeddings(settings)
    rag = RAGService(
        gateway,
        embeddings,
        top_k=settings.rag_top_k,
        similarity_threshold=settings.rag_similarity_threshold,
    )
    safety_agent = MedicineSafetyAgent(rag=rag)
    members, medications = await safety_agent.load_family(gateway, str(family_id))
    safety_result = await safety_agent.analyze(
        members=members,
        medications=medications,
        family_id=str(family_id),
    )
    safety_output = safety_result.output or MedicineSafetyOutput(family_id=str(family_id))

    cost_result = await CostSaverAgent().analyze(members=members, medications=medications)
    cost_output = cost_result.output or CostSaverOutput()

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
    )
