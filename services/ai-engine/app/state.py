"""Typed shared state for the Arogya Brain LangGraph supervisor.

Matches the ArogyaGraphState definition in knowledge.md Section 3.1.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class ArogyaGraphState(BaseModel):
    run_id: str
    family_id: str
    member_id: str
    trigger_type: Literal["document_upload", "wearable_alert", "what_if", "voice_query"]
    raw_input: dict
    extracted_document: Optional[dict] = None
    member_twin: dict  # Current snapshot of Digital Twin
    specialist_outputs: dict[str, dict] = Field(default_factory=dict)  # agent_name -> structured output
    causal_analysis: Optional[dict] = None
    conflicts_detected: list[dict] = Field(default_factory=list)
    debate_log: list[dict] = Field(default_factory=list)  # Max 2 rounds + Moderator synthesis
    foresight_simulation: Optional[dict] = None
    safety_verdict: Optional[dict] = None
    final_plan: Optional[dict] = None
    confidence_score: int = 0  # 0 to 100
    doctor_review_required: bool = True
    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
