"""Typed agent state models (Section 3.1 models for the agent pipeline)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..schemas import DocType, Language
from .guidance import GENERAL_INFORMATION_LABEL, GUIDANCE_LINE_EN

Classification = Literal["low", "normal", "borderline", "high", "critical", "unknown"]
DocumentStatus = Literal[
    "uploaded", "processing", "extracted", "needs_confirmation", "failed", "reviewed"
]
AgentStatus = Literal["ok", "degraded"]
Severity = Literal["info", "low", "moderate", "high", "critical"]
MatrixSeverity = Literal["none", "info", "low", "moderate", "high", "critical"]
TriggerType = Literal["document_upload", "wearable_alert", "what_if", "voice_query"]


class LabValue(BaseModel):
    """One printed lab value. Classification is set by the deterministic rules."""

    model_config = ConfigDict(extra="ignore")

    test_name: str = Field(min_length=1, max_length=160)
    test_code: str | None = Field(default=None, max_length=32)
    value_numeric: float | None = None
    value_text: str | None = Field(default=None, max_length=120)
    unit: str | None = Field(default=None, max_length=40)
    reference_low: float | None = None
    reference_high: float | None = None
    reference_text: str | None = Field(default=None, max_length=120)
    measured_at: date | None = None
    classification: Classification = "unknown"
    explanation: str = ""
    confirmed_by_user: bool = False

    @model_validator(mode="after")
    def _value_present(self) -> LabValue:
        text = (self.value_text or "").strip()
        if self.value_numeric is None and not text:
            raise ValueError("A lab value needs value_numeric or value_text.")
        if self.value_numeric is None:
            self.value_text = text
        return self

    def value_display(self) -> str:
        if self.value_numeric is not None:
            number = self.value_numeric
            if float(number).is_integer():
                return str(int(number))
            return f"{number:g}"
        return (self.value_text or "").strip()


class Medicine(BaseModel):
    """One medicine printed on a prescription or report."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=160)
    dosage: str | None = Field(default=None, max_length=120)
    frequency: str | None = Field(default=None, max_length=200)
    route: str = Field(default="oral", max_length=40)
    purpose: str | None = Field(default=None, max_length=200)
    prescriber: str | None = Field(default=None, max_length=160)
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool = True
    confirmed_by_user: bool = False


class Citation(BaseModel):
    """One knowledge-base chunk used to support a finding."""

    model_config = ConfigDict(extra="ignore")

    chunk_id: str = Field(min_length=1, max_length=160)
    source: str = Field(default="", max_length=300)
    title: str = Field(default="", max_length=300)
    snippet: str = Field(default="", max_length=600)


class Finding(BaseModel):
    """A printed fact or safety flag worth showing. Never a diagnosis."""

    model_config = ConfigDict(extra="ignore")

    category: str = Field(default="observation", max_length=60)
    title: str | None = Field(default=None, max_length=200)
    description: str = Field(min_length=1, max_length=600)
    severity: Severity = "info"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence: str | None = Field(default=None, max_length=300)
    citation_chunk_ids: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    member_id: str | None = None
    member_name: str | None = None
    medicine_ids: list[str] = Field(default_factory=list)
    medicine_names: list[str] = Field(default_factory=list)
    question: str | None = Field(default=None, max_length=400)
    title_ta: str | None = Field(default=None, max_length=200)
    description_ta: str | None = Field(default=None, max_length=600)
    question_ta: str | None = Field(default=None, max_length=400)


class ExtractedDocument(BaseModel):
    """Structured output of the Document Vision agent."""

    model_config = ConfigDict(extra="ignore")

    doc_type: DocType = "other"
    title: str | None = Field(default=None, max_length=200)
    doc_date: date | None = None
    language: Language = "en"
    patient_name: str | None = Field(default=None, max_length=160)
    patient_age: int | None = Field(default=None, ge=0, le=130)
    patient_gender: str | None = Field(default=None, max_length=32)
    lab_values: list[LabValue] = Field(default_factory=list)
    medicines: list[Medicine] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    overall_ocr_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    status: DocumentStatus = "uploaded"
    injection_removed: int = Field(default=0, ge=0)


class ExplanationItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    test_name: str = Field(min_length=1, max_length=160)
    explanation: str = Field(min_length=1, max_length=800)


class LabExplanations(BaseModel):
    """LLM output for the Lab Expert: explanation text only."""

    model_config = ConfigDict(extra="ignore")

    explanations: list[ExplanationItem] = Field(default_factory=list)


class LabExpertOutput(BaseModel):
    lab_values: list[LabValue] = Field(default_factory=list)
    classification_counts: dict[str, int] = Field(default_factory=dict)


class SaveResult(BaseModel):
    lab_results_saved: int = 0
    medications_saved: int = 0


class ExtractionResponse(BaseModel):
    document: ExtractedDocument
    saved: SaveResult = Field(default_factory=SaveResult)
    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class MedicineMatrixRow(BaseModel):
    """One medicine in the member-by-medicine safety matrix."""

    medicine_id: str
    name: str
    dosage: str | None = None
    ingredients: list[str] = Field(default_factory=list)
    severity: MatrixSeverity = "none"
    citations: list[Citation] = Field(default_factory=list)


class MemberMedicineMatrix(BaseModel):
    """All active medicines and safety severity for one family member."""

    member_id: str
    member_name: str
    nickname: str | None = None
    relationship: str | None = None
    age: int | None = None
    conditions: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    medicines: list[MedicineMatrixRow] = Field(default_factory=list)


class MedicineSafetyOutput(BaseModel):
    family_id: str | None = None
    findings: list[Finding] = Field(default_factory=list)
    interaction_matrix: list[MemberMedicineMatrix] = Field(default_factory=list)
    no_reliable_reference_found: bool = False


class CostSavingSuggestion(BaseModel):
    """One same-salt generic suggestion. Every price is approximate."""

    member_id: str | None = None
    member_name: str | None = None
    medicine_id: str | None = None
    medicine_name: str
    dosage: str | None = None
    salt: str
    generic_name: str
    brand_name: str | None = None
    brand_price_approx_inr: float | None = None
    generic_price_approx_inr: float | None = None
    jan_aushadhi: bool = False
    jan_aushadhi_price_approx_inr: float | None = None
    estimated_saving_approx_inr: float | None = None
    pack: str | None = None
    price_label: str = "approximate"


class CostSaverOutput(BaseModel):
    suggestions: list[CostSavingSuggestion] = Field(default_factory=list)
    total_potential_saving_approx_inr: float = 0.0
    prices_approximate: bool = True
    price_note: str = "All prices are approximate and may vary by pharmacy, pack size and city."


class MedicineSafetyResponse(BaseModel):
    """Response for GET /families/{id}/medicine-safety."""

    family_id: str
    findings: list[Finding] = Field(default_factory=list)
    interaction_matrix: list[MemberMedicineMatrix] = Field(default_factory=list)
    cost_savings: list[CostSavingSuggestion] = Field(default_factory=list)
    total_potential_saving_approx_inr: float = 0.0
    prices_approximate: bool = True
    price_note: str = "All prices are approximate and may vary by pharmacy, pack size and city."
    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    unreviewed_items: list[str] = Field(default_factory=list)
    review_notice: str | None = None
    disclaimer: str = (
        "Arogya Brain is not a doctor. These are safety notes for discussion only, "
        "not a diagnosis or prescription. Do not start, stop or change any medicine "
        "without your doctor."
    )


OverallSafetyLevel = Literal["safe", "caution", "high_risk"]


class MemberSafetyResponse(BaseModel):
    """Response for the member-scoped medicine safety workspace."""

    family_id: str
    member_id: str
    member_name: str
    overall_level: OverallSafetyLevel = "safe"
    findings: list[Finding] = Field(default_factory=list)
    active_medicine_count: int = 0
    total_medicine_count: int = 0
    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    unreviewed_items: list[str] = Field(default_factory=list)
    review_notice: str | None = None
    disclaimer: str = (
        "Arogya Brain is not a doctor. These are safety notes for discussion only, "
        "not a diagnosis or prescription. Do not start, stop or change any medicine "
        "without your doctor."
    )


T = TypeVar("T", bound=BaseModel)


class AgentResult(BaseModel, Generic[T]):
    """Outcome of one agent: status, output and degraded bookkeeping."""

    agent: str
    status: AgentStatus = "ok"
    output: T | None = None
    provider: str | None = None
    model: str | None = None
    mode: Literal["llm", "rule_fallback", "deterministic", "degraded"] = "llm"
    repair_attempts: int = 0
    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    injection_removed: int = Field(default=0, ge=0)


class AgentState(BaseModel):
    """Section 3.1 shared state for specialist agents."""

    run_id: str | None = None
    family_id: str
    member_id: str
    trigger_type: TriggerType = "document_upload"
    raw_input: dict[str, Any] = Field(default_factory=dict)
    extracted_document: ExtractedDocument | None = None
    specialist_outputs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    causal_analysis: dict[str, Any] | None = None
    conflicts_detected: list[dict[str, Any]] = Field(default_factory=list)
    debate_log: list[dict[str, Any]] = Field(default_factory=list)
    foresight_simulation: dict[str, Any] | None = None
    safety_verdict: dict[str, Any] | None = None
    final_plan: dict[str, Any] | None = None
    confidence_score: int = Field(default=0, ge=0, le=100)
    doctor_review_required: bool = True
    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase 5: trends, care plan, reminders and emergency summary
# ---------------------------------------------------------------------------
TrendDirection = Literal["rising", "falling", "stable", "not_enough_history"]
TrendRiskFlag = Literal[
    "none",
    "moving_toward_borderline_high",
    "moving_toward_high",
    "already_high_and_rising",
    "moving_toward_borderline_low",
    "moving_toward_low",
    "already_low_and_falling",
]
InformationLabel = Literal["citation", "general information"]


class TrendExplanations(BaseModel):
    """LLM output for Trend Risk: explanation text only."""

    model_config = ConfigDict(extra="ignore")

    explanations: list[ExplanationItem] = Field(default_factory=list)


class TrendPoint(BaseModel):
    """One numeric lab result in a trend series, labelled confirmed or not."""

    lab_result_id: str | None = None
    document_id: str | None = None
    measured_at: date | None = None
    value: float
    unit: str | None = None
    flag: Classification = "unknown"
    confirmed_by_user: bool = False


class TrendItem(BaseModel):
    """Deterministic trend for one member and one lab test."""

    member_id: str
    test_name: str
    test_code: str | None = None
    unit: str | None = None
    direction: TrendDirection = "not_enough_history"
    point_count: int = 0
    confirmed_count: int = 0
    unconfirmed_count: int = 0
    points: list[TrendPoint] = Field(default_factory=list)
    first_value: float | None = None
    latest_value: float | None = None
    total_change: float | None = None
    rate_per_month: float | None = None
    latest_flag: Classification = "unknown"
    risk_flag: TrendRiskFlag = "none"
    risk_label: str = "No clear risk flag"
    explanation: str = ""
    normal_low: float | None = None
    normal_high: float | None = None
    borderline_low: float | None = None
    borderline_high: float | None = None
    critical_low: float | None = None
    critical_high: float | None = None


class TrendRiskOutput(BaseModel):
    family_id: str | None = None
    member_id: str
    member_name: str
    age: int | None = None
    gender: str | None = None
    trends: list[TrendItem] = Field(default_factory=list)
    not_enough_history: bool = False
    guidance_line: str = GUIDANCE_LINE_EN


class TrendRiskResponse(TrendRiskOutput):
    """Response for GET /families/{id}/members/{mid}/trends."""

    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    unreviewed_items: list[str] = Field(default_factory=list)
    review_notice: str | None = None
    disclaimer: str = GUIDANCE_LINE_EN


class CareStatement(BaseModel):
    """One guidance statement with a citation or the general-information label."""

    text: str = Field(min_length=1, max_length=800)
    label: InformationLabel = GENERAL_INFORMATION_LABEL  # type: ignore[assignment]
    citation_chunk_ids: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


class SuggestedTest(BaseModel):
    """One rule-based follow-up test suggestion."""

    rule_id: str | None = None
    name: str
    timing: str
    reason: str
    label: InformationLabel = GENERAL_INFORMATION_LABEL  # type: ignore[assignment]
    citation_chunk_ids: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)


class ReminderScheduleItem(BaseModel):
    """One medicine reminder in the care plan and the reminders table."""

    title: str = ""
    medicine_id: str | None = None
    medicine_name: str
    dosage: str | None = None
    frequency: str | None = None
    instructions: str = ""
    is_as_needed: bool = False
    times: list[str] = Field(default_factory=list)
    schedule_cron: str = "0 9 * * *"
    schedule_description: str = ""
    reminder_id: str | None = None


class CarePlanOutput(BaseModel):
    family_id: str | None = None
    member_id: str
    member_name: str
    language: Literal["en", "ta"] = "en"
    simple_explanation: list[CareStatement] = Field(default_factory=list)
    suggested_tests: list[SuggestedTest] = Field(default_factory=list)
    doctor_questions: list[CareStatement] = Field(default_factory=list)
    medicine_reminders: list[ReminderScheduleItem] = Field(default_factory=list)
    disclaimer: str = GUIDANCE_LINE_EN
    no_reliable_reference_found: bool = False


class CarePlanResponse(CarePlanOutput):
    """Response for POST /families/{id}/members/{mid}/care-plan."""

    degraded_agents: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    unreviewed_items: list[str] = Field(default_factory=list)
    review_notice: str | None = None
    general_information_label: str = GENERAL_INFORMATION_LABEL


class EmergencyContact(BaseModel):
    name: str | None = None
    phone: str | None = None


class EmergencyMedicine(BaseModel):
    name: str
    dosage: str | None = None
    frequency: str | None = None


class EmergencySummary(BaseModel):
    """Read-only one-page emergency summary. It carries no IDs or tokens."""

    name: str
    age: int | None = None
    blood_group: str | None = None
    allergies: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    active_medicines: list[EmergencyMedicine] = Field(default_factory=list)
    emergency_contact: EmergencyContact = Field(default_factory=EmergencyContact)
    preferred_language: str = "en"
    generated_at: datetime | None = None


class EmergencySummaryCreateResponse(BaseModel):
    link_id: str
    family_id: str
    member_id: str
    url: str
    expires_at: datetime
    ttl_hours: int = 24
    qr_data_url: str
    summary: EmergencySummary
    disclaimer: str = GUIDANCE_LINE_EN


class EmergencyRevokeResponse(BaseModel):
    revoked: bool = True
    revoked_count: int = 1
    link_id: str | None = None
    revoked_at: datetime | None = None
