"""LangGraph supervisor skeleton for Arogya Brain (Phase 1).

Phase 1 wires the core safety path only:

    START -> intake -> guardrails -> (emergency ? safety_critic : reasoning)
          -> reasoning -> safety_critic -> finalize -> END

The full specialist / debate / foresight loop is added in later phases. Every
output carries a disclaimer and doctor_review_required = True. The engine never
diagnoses, prescribes, or changes a dose.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from langgraph.graph import END, START, StateGraph

from .config import Settings
from .llm import LLMClient, LLMUnavailableError
from .state import ArogyaGraphState

logger = logging.getLogger(__name__)

DISCLAIMER_EN = (
    "Arogya Brain is not a doctor. This is health information only, not a "
    "diagnosis or a prescription. Do not start, stop, or change any medicine "
    "dose without your doctor."
)
DISCLAIMER_TA = (
    "அரோக்யா பிரெயின் ஒரு மருத்துவர் அல்ல. இது மருத்துவ தகவல் மட்டுமே; "
    "நோய் கண்டறிதல் அல்லது மருந்துச்சீட்டு அல்ல. மருத்துவரின் ஆலோசனை இல்லாமல் "
    "எந்த மருந்தையும் நிறுத்தவோ, அளவை மாற்றவோ வேண்டாம்."
)

EMERGENCY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("chest_pain", re.compile(r"\b(chest pain|chest tightness|pressure in (the )?chest)\b", re.IGNORECASE)),
    ("breathing_difficulty", re.compile(r"\b(cannot breathe|can't breathe|shortness of breath|breathless|gasping)\b", re.IGNORECASE)),
    ("loss_of_consciousness", re.compile(r"\b(unconscious|fainted|passed out|not responding)\b", re.IGNORECASE)),
    ("self_harm", re.compile(r"\b(suicid(e|al)|self[- ]harm|end my life|kill myself)\b", re.IGNORECASE)),
    ("heavy_bleeding", re.compile(r"\b(heavy bleeding|bleeding heavily|vomiting blood|blood in vomit)\b", re.IGNORECASE)),
    ("stroke_signs", re.compile(r"\b(slurred speech|face droop|drooping face|weakness on one side|sudden numbness)\b", re.IGNORECASE)),
    ("seizure", re.compile(r"\b(seizure|convulsion|fits)\b", re.IGNORECASE)),
]

SYSTEM_PROMPT = (
    "You are the health information assistant inside Arogya Brain, a family health "
    "app used in Tamil Nadu, India. Rules: never diagnose, never prescribe, never "
    "suggest starting, stopping, or changing any medicine dose. Speak in short, "
    "simple sentences. If the user writes in Tanglish or Tamil, you may answer in "
    "simple English with key Tamil words in brackets. Explain what the values or "
    "records may mean, what to ask the doctor, and when to seek care. Never claim "
    "to be a doctor. Keep the answer under 120 words. End with a one-line reminder "
    "to review with a doctor."
)


def _flatten_raw_input(raw_input: dict[str, Any]) -> str:
    """Turn the raw input into searchable plain text."""
    parts: list[str] = []
    for value in raw_input.values():
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, (int, float, bool)):
            parts.append(str(value))
        else:
            parts.append(json.dumps(value, ensure_ascii=False, default=str))
    return "\n".join(parts)


def _find_emergency_patterns(text: str) -> list[str]:
    matched: list[str] = []
    for name, pattern in EMERGENCY_PATTERNS:
        if pattern.search(text):
            matched.append(name)
    return matched


def build_graph(settings: Settings) -> Any:
    """Compile the Phase 1 LangGraph supervisor."""
    llm = LLMClient(settings)

    async def intake(state: ArogyaGraphState) -> dict[str, Any]:
        updates: dict[str, Any] = {}

        document_text = state.raw_input.get("document_text")
        if isinstance(document_text, str) and document_text.strip():
            updates["extracted_document"] = {
                "source": state.raw_input.get("source", "inline_text"),
                "doc_type": state.raw_input.get("doc_type", "other"),
                "raw_text": document_text.strip()[:8000],
            }

        if not state.raw_input:
            updates["errors"] = state.errors + ["raw_input_empty"]

        if not state.member_twin:
            updates["member_twin"] = {
                "member_id": state.member_id,
                "snapshot": "empty",
            }

        return updates

    async def guardrails(state: ArogyaGraphState) -> dict[str, Any]:
        text = _flatten_raw_input(state.raw_input)
        if state.extracted_document:
            text += "\n" + str(state.extracted_document.get("raw_text", ""))

        matched = _find_emergency_patterns(text)
        if matched:
            return {
                "safety_verdict": {
                    "verdict": "emergency_referral",
                    "matched_red_flags": matched,
                    "doctor_review_required": True,
                }
            }
        return {"safety_verdict": {"verdict": "continue", "matched_red_flags": []}}

    def route_after_guardrails(state: ArogyaGraphState) -> str:
        if state.safety_verdict and state.safety_verdict.get("verdict") == "emergency_referral":
            return "emergency"
        return "reasoning"

    async def reasoning(state: ArogyaGraphState) -> dict[str, Any]:
        user_prompt = (
            f"Trigger: {state.trigger_type}\n"
            f"Member twin snapshot: {json.dumps(state.member_twin, ensure_ascii=False, default=str)[:1500]}\n"
            f"Input: {json.dumps(state.raw_input, ensure_ascii=False, default=str)[:3000]}"
        )
        specialist_outputs = dict(state.specialist_outputs)
        degraded = list(state.degraded_agents)

        try:
            result = await llm.generate(SYSTEM_PROMPT, user_prompt)
            specialist_outputs["health_summary"] = {
                "provider": result.provider,
                "model": result.model,
                "text": result.text,
                "mode": "llm",
            }
            for item in result.degraded:
                if item not in degraded:
                    degraded.append(f"llm:{item}")
        except LLMUnavailableError as exc:
            logger.warning("All LLM providers failed: %s", exc)
            if "health_summary_llm" not in degraded:
                degraded.append("health_summary_llm")
            specialist_outputs["health_summary"] = {
                "provider": "deterministic_fallback",
                "model": "rules-v1",
                "mode": "degraded",
                "text": (
                    "No language model is available right now. The input was saved. "
                    "Please share the report or readings with your doctor for review."
                ),
            }

        return {"specialist_outputs": specialist_outputs, "degraded_agents": degraded}

    async def safety_critic(state: ArogyaGraphState) -> dict[str, Any]:
        degraded = list(state.degraded_agents)
        verdict = state.safety_verdict or {}
        disclaimer = f"{DISCLAIMER_EN} {DISCLAIMER_TA}"

        if verdict.get("verdict") == "emergency_referral":
            plan = {
                "title": "Urgent: seek medical help now",
                "summary": (
                    "Your message contains signs that can need emergency care. "
                    "Do not wait for an app reply. Call 108 for an ambulance or go "
                    "to the nearest emergency department now."
                ),
                "next_steps": [
                    "Call 108 (ambulance) or 112 (emergency) now, or go to the nearest hospital.",
                    "Do not drive yourself if you feel very unwell.",
                    "Show this message and the person's medicines to the doctor.",
                ],
                "doctor_review_required": True,
                "disclaimer": disclaimer,
            }
            return {
                "final_plan": plan,
                "safety_verdict": {
                    **verdict,
                    "disclaimer_included": True,
                    "doctor_review_required": True,
                },
                "confidence_score": 95,
                "doctor_review_required": True,
                "degraded_agents": degraded,
            }

        summary_output = state.specialist_outputs.get("health_summary", {})
        summary_text = str(summary_output.get("text", "")).strip()
        if not summary_text:
            summary_text = (
                "No summary was produced. Please review the input with your doctor."
            )
            if "health_summary_missing" not in degraded:
                degraded.append("health_summary_missing")

        # Confidence is capped below 100 because this is never a diagnosis.
        base_confidence = 72 if summary_output.get("mode") == "llm" else 45
        penalty = 8 * len(degraded)
        confidence = max(20, min(85, base_confidence - penalty))

        plan = {
            "title": "Health information summary",
            "summary": summary_text,
            "next_steps": [
                "Review this information with your doctor.",
                "Do not start, stop, or change any medicine dose on your own.",
            ],
            "doctor_review_required": True,
            "confidence_score": confidence,
            "disclaimer": disclaimer,
        }
        return {
            "final_plan": plan,
            "safety_verdict": {
                **verdict,
                "disclaimer_included": True,
                "doctor_review_required": True,
            },
            "confidence_score": confidence,
            "doctor_review_required": True,
            "degraded_agents": degraded,
        }

    async def finalize(state: ArogyaGraphState) -> dict[str, Any]:
        """Last line of defence: no plan may leave without disclaimer and flag."""
        plan = dict(state.final_plan or {})
        plan.setdefault("title", "Health information summary")
        plan.setdefault(
            "summary",
            "No summary was produced. Please review the input with your doctor.",
        )
        plan.setdefault("next_steps", ["Review this information with your doctor."])
        plan["doctor_review_required"] = True
        plan["disclaimer"] = f"{DISCLAIMER_EN} {DISCLAIMER_TA}"
        if "confidence_score" not in plan:
            plan["confidence_score"] = state.confidence_score

        return {
            "final_plan": plan,
            "doctor_review_required": True,
            "confidence_score": int(plan.get("confidence_score", state.confidence_score)),
        }

    builder = StateGraph(ArogyaGraphState)
    builder.add_node("intake", intake)
    builder.add_node("guardrails", guardrails)
    builder.add_node("reasoning", reasoning)
    builder.add_node("safety_critic", safety_critic)
    builder.add_node("finalize", finalize)

    builder.add_edge(START, "intake")
    builder.add_edge("intake", "guardrails")
    builder.add_conditional_edges(
        "guardrails",
        route_after_guardrails,
        {"reasoning": "reasoning", "emergency": "safety_critic"},
    )
    builder.add_edge("reasoning", "safety_critic")
    builder.add_edge("safety_critic", "finalize")
    builder.add_edge("finalize", END)

    return builder.compile()
