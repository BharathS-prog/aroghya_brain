"""Pydantic request and response models (Pydantic v2)."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DocType = Literal[
    "lab_report", "prescription", "discharge_summary", "imaging", "wearable_export", "other"
]
Language = Literal["en", "ta", "tanglish"]
PrimaryLanguage = Literal["en", "ta"]
Relation = Literal[
    "self",
    "father",
    "mother",
    "grandfather",
    "grandmother",
    "son",
    "daughter",
    "spouse",
    "brother",
    "sister",
    "other",
]
Gender = Literal["male", "female", "other", "undisclosed"]
BloodGroup = Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]


class _RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _ResponseModel(BaseModel):
    model_config = ConfigDict(extra="ignore", from_attributes=True)


def _clean_tag_list(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in values:
        tag = " ".join(str(item).strip().split())
        if not tag:
            continue
        if len(tag) > 80:
            raise ValueError("Each tag must be 80 characters or fewer.")
        key = tag.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(tag)
    if len(cleaned) > 30:
        raise ValueError("Use 30 tags or fewer.")
    return cleaned


# ---------------------------------------------------------------------------
# Families
# ---------------------------------------------------------------------------
class FamilyCreate(_RequestModel):
    name: str = Field(min_length=1, max_length=120)
    primary_language: PrimaryLanguage = "en"

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Family name cannot be empty.")
        return cleaned


class FamilyUpdate(_RequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    primary_language: PrimaryLanguage | None = None
    delete_raw_uploads_after_ocr: bool | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Family name cannot be empty.")
        return cleaned

    @model_validator(mode="after")
    def _check_update(self) -> FamilyUpdate:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Family name cannot be null.")
        if "primary_language" in self.model_fields_set and self.primary_language is None:
            raise ValueError("Primary language cannot be null.")
        if (
            "delete_raw_uploads_after_ocr" in self.model_fields_set
            and self.delete_raw_uploads_after_ocr is None
        ):
            raise ValueError("delete_raw_uploads_after_ocr cannot be null.")
        return self


class FamilyOut(_ResponseModel):
    id: str
    name: str
    primary_language: str = "en"
    created_by: str | None = None
    delete_raw_uploads_after_ocr: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None
    role: str | None = None


# ---------------------------------------------------------------------------
# Family members
# ---------------------------------------------------------------------------
class MemberCreate(_RequestModel):
    display_name: str = Field(min_length=1, max_length=120)
    nickname: str | None = Field(default=None, max_length=120)
    relation: Relation
    date_of_birth: date | None = None
    gender: Gender | None = None
    blood_group: BloodGroup | None = None
    height_cm: float | None = Field(default=None, ge=30, le=260)
    weight_kg: float | None = Field(default=None, ge=1, le=400)
    conditions: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    family_history: list[str] = Field(default_factory=list)
    preferred_language: PrimaryLanguage = "en"
    emergency_contact_name: str | None = Field(default=None, max_length=120)
    emergency_contact_phone: str | None = Field(default=None, max_length=40)

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be empty.")
        return cleaned

    @field_validator("nickname", "emergency_contact_name", "emergency_contact_phone")
    @classmethod
    def _strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("emergency_contact_phone")
    @classmethod
    def _check_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not re.fullmatch(r"[0-9+\-\s()]+", cleaned):
            raise ValueError("Enter a valid phone number.")
        digits = re.sub(r"\D", "", cleaned)
        if not 7 <= len(digits) <= 15:
            raise ValueError("Enter a valid phone number.")
        return cleaned

    @field_validator("conditions", "allergies", "family_history")
    @classmethod
    def _clean_tags(cls, value: list[str]) -> list[str]:
        return _clean_tag_list(value)


class MemberUpdate(_RequestModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    nickname: str | None = Field(default=None, max_length=120)
    relation: Relation | None = None
    date_of_birth: date | None = None
    gender: Gender | None = None
    blood_group: BloodGroup | None = None
    height_cm: float | None = Field(default=None, ge=30, le=260)
    weight_kg: float | None = Field(default=None, ge=1, le=400)
    conditions: list[str] | None = None
    allergies: list[str] | None = None
    family_history: list[str] | None = None
    preferred_language: PrimaryLanguage | None = None
    emergency_contact_name: str | None = Field(default=None, max_length=120)
    emergency_contact_phone: str | None = Field(default=None, max_length=40)

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be empty.")
        return cleaned

    @field_validator("nickname", "emergency_contact_name", "emergency_contact_phone")
    @classmethod
    def _strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("emergency_contact_phone")
    @classmethod
    def _check_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if not re.fullmatch(r"[0-9+\-\s()]+", cleaned):
            raise ValueError("Enter a valid phone number.")
        digits = re.sub(r"\D", "", cleaned)
        if not 7 <= len(digits) <= 15:
            raise ValueError("Enter a valid phone number.")
        return cleaned

    @field_validator("conditions", "allergies", "family_history")
    @classmethod
    def _clean_tags(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return _clean_tag_list(value)

    @model_validator(mode="before")
    @classmethod
    def _accept_aliases(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data
        values = dict(data)
        if "chronic_conditions" in values:
            alias = values.pop("chronic_conditions")
            if "conditions" not in values:
                values["conditions"] = alias
        contact = values.pop("emergency_contact", None)
        if isinstance(contact, dict):
            if "name" in contact and "emergency_contact_name" not in values:
                values["emergency_contact_name"] = contact.get("name")
            if "phone" in contact and "emergency_contact_phone" not in values:
                values["emergency_contact_phone"] = contact.get("phone")
        if "age" in values:
            age = values.pop("age")
            if "date_of_birth" not in values:
                if age is None:
                    values["date_of_birth"] = None
                else:
                    if isinstance(age, bool) or not isinstance(age, int) or not 0 <= age <= 130:
                        raise ValueError("age must be a whole number between 0 and 130.")
                    values["date_of_birth"] = date(date.today().year - age, 1, 1).isoformat()
        return values

    @model_validator(mode="after")
    def _check_update(self) -> MemberUpdate:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        not_nullable = (
            "display_name",
            "relation",
            "conditions",
            "allergies",
            "family_history",
            "preferred_language",
        )
        for field_name in not_nullable:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self


class MemberOut(_ResponseModel):
    id: str
    family_id: str
    user_id: str | None = None
    display_name: str
    nickname: str | None = None
    relation: str
    date_of_birth: date | None = None
    gender: str | None = None
    blood_group: str | None = None
    height_cm: float | None = None
    weight_kg: float | None = None
    conditions: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    family_history: list[str] = Field(default_factory=list)
    preferred_language: str = "en"
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
class DocumentOut(_ResponseModel):
    id: str
    family_id: str
    member_id: str
    uploaded_by: str | None = None
    doc_type: str
    title: str
    doc_date: date | None = None
    language: str = "en"
    status: str
    source_file_path: str | None = None
    file_hash: str | None = None
    file_name: str | None = None
    mime_type: str | None = None
    file_size_bytes: int | None = None
    raw_text: str | None = None
    ocr_text: str | None = None
    ocr_confidence: float | None = None
    summary_en: str | None = None
    summary_ta: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SignedUrlResponse(BaseModel):
    url: str
    expires_in: int


# ---------------------------------------------------------------------------
# Care plan (Phase 5)
# ---------------------------------------------------------------------------
class CarePlanRequest(_RequestModel):
    language: PrimaryLanguage | None = None
    create_reminders: bool = True


# ---------------------------------------------------------------------------
# Extraction review and Phase 6 helpers
# ---------------------------------------------------------------------------
LabFlag = Literal[
    "low",
    "normal",
    "borderline",
    "high",
    "critical",
    "critical_low",
    "critical_high",
    "unknown",
]


class LabResultOut(_ResponseModel):
    id: str
    family_id: str
    member_id: str
    document_id: str | None = None
    test_name: str
    test_code: str | None = None
    value_numeric: float | None = None
    value_text: str | None = None
    unit: str | None = None
    reference_low: float | None = None
    reference_high: float | None = None
    reference_text: str | None = None
    flag: str = "unknown"
    measured_at: date | None = None
    confirmed_by_user: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MedicationOut(_ResponseModel):
    id: str
    family_id: str
    member_id: str
    document_id: str | None = None
    name: str
    dosage: str | None = None
    frequency: str | None = None
    route: str = "oral"
    purpose: str | None = None
    prescriber: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool = True
    confirmed_by_user: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MedicationCreate(_RequestModel):
    name: str = Field(min_length=1, max_length=160)
    dosage: str | None = Field(default=None, max_length=120)
    frequency: str | None = Field(default=None, max_length=200)
    route: str = Field(default="oral", max_length=40)
    purpose: str | None = Field(default=None, max_length=200)
    prescriber: str | None = Field(default=None, max_length=160)
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("Medicine name cannot be empty.")
        return cleaned

    @field_validator("dosage", "frequency", "route", "purpose", "prescriber")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class MedicationUpdate(_RequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    dosage: str | None = Field(default=None, max_length=120)
    frequency: str | None = Field(default=None, max_length=200)
    route: str | None = Field(default=None, max_length=40)
    purpose: str | None = Field(default=None, max_length=200)
    prescriber: str | None = Field(default=None, max_length=160)
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("Medicine name cannot be empty.")
        return cleaned

    @field_validator("dosage", "frequency", "route", "purpose", "prescriber")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def _check_update(self) -> MedicationUpdate:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null.")
        if "is_active" in self.model_fields_set and self.is_active is None:
            raise ValueError("is_active cannot be null.")
        if "route" in self.model_fields_set and self.route is None:
            raise ValueError("route cannot be null.")
        return self


class DocumentExtractionOut(_ResponseModel):
    """One document with its extracted lab values and medicines."""

    document: DocumentOut
    lab_results: list[LabResultOut] = Field(default_factory=list)
    medications: list[MedicationOut] = Field(default_factory=list)
    all_confirmed: bool = False


class LabResultEdit(_RequestModel):
    id: str = Field(min_length=1, max_length=64)
    test_name: str | None = Field(default=None, min_length=1, max_length=160)
    test_code: str | None = Field(default=None, max_length=32)
    value_numeric: float | None = None
    value_text: str | None = Field(default=None, max_length=120)
    unit: str | None = Field(default=None, max_length=40)
    reference_low: float | None = None
    reference_high: float | None = None
    reference_text: str | None = Field(default=None, max_length=120)
    measured_at: date | None = None

    @model_validator(mode="after")
    def _check_edit(self) -> LabResultEdit:
        if not (self.model_fields_set - {"id"}):
            raise ValueError("Provide at least one field to edit.")
        if "test_name" in self.model_fields_set and self.test_name is None:
            raise ValueError("test_name cannot be null.")
        return self


class MedicationEdit(_RequestModel):
    id: str = Field(min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    dosage: str | None = Field(default=None, max_length=120)
    frequency: str | None = Field(default=None, max_length=200)
    route: str | None = Field(default=None, max_length=40)
    purpose: str | None = Field(default=None, max_length=200)
    prescriber: str | None = Field(default=None, max_length=160)
    start_date: date | None = None
    end_date: date | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _check_edit(self) -> MedicationEdit:
        if not (self.model_fields_set - {"id"}):
            raise ValueError("Provide at least one field to edit.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null.")
        if "is_active" in self.model_fields_set and self.is_active is None:
            raise ValueError("is_active cannot be null.")
        return self


class ExtractionReviewRequest(_RequestModel):
    confirm: bool = False
    lab_results: list[LabResultEdit] = Field(default_factory=list)
    medications: list[MedicationEdit] = Field(default_factory=list)


class ExtractionReviewResponse(_ResponseModel):
    document: DocumentOut
    lab_results: list[LabResultOut] = Field(default_factory=list)
    medications: list[MedicationOut] = Field(default_factory=list)
    updated_lab_results: int = 0
    updated_medications: int = 0
    confirmed: bool = False
    all_confirmed: bool = False


class ReminderOut(_ResponseModel):
    id: str
    family_id: str
    member_id: str
    title: str
    reminder_type: str = "custom"
    schedule_cron: str
    schedule_description: str | None = None
    channel: str = "telegram"
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    last_delivered_at: datetime | None = None
    opted_out: bool = False
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AccountDeleteResponse(_ResponseModel):
    deleted: bool = True
    user_id: str
    deleted_families: int = 0
    removed_memberships: int = 0
    auth_user_deleted: bool = True


# ---------------------------------------------------------------------------
# Privacy: versioned consent records (DPDP)
# ---------------------------------------------------------------------------
class ConsentGrantRequest(_RequestModel):
    notice_version: str = Field(min_length=1, max_length=40)
    purpose: Literal["health_data_processing"] = "health_data_processing"


class ConsentOut(_ResponseModel):
    id: str
    user_id: str
    notice_version: str
    purpose: str
    granted: bool = True
    granted_at: datetime | None = None
    withdrawn_at: datetime | None = None
    created_at: datetime | None = None


class ConsentStatusOut(_ResponseModel):
    notice_version: str
    active: bool = False
    latest: ConsentOut | None = None
    history: list[ConsentOut] = Field(default_factory=list)


class ConsentWithdrawResponse(_ResponseModel):
    withdrawn: bool = True
    withdrawn_count: int = 0
    withdrawn_at: datetime | None = None


# ---------------------------------------------------------------------------
# Phase 8: pilot onboarding, plans, payments, WhatsApp and feedback
# ---------------------------------------------------------------------------
_HH_MM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_PHONE_RE = re.compile(r"^\+?[1-9]\d{7,14}$")


class InviteRedeemRequest(_RequestModel):
    code: str = Field(min_length=3, max_length=64)

    @field_validator("code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        return value.strip().upper()


class InviteRedeemResponse(_ResponseModel):
    enrolled: bool = True
    plan_code: str
    invite_code: str | None = None


class PlanOut(_ResponseModel):
    code: str
    name: str
    price_inr: float = 0
    billing_period: str = "pilot"
    max_members: int = 5
    max_uploads_per_month: int = 20
    is_active: bool = True


class UsageOut(_ResponseModel):
    members: int = 0
    uploads_this_month: int = 0
    max_members: int | None = None
    max_uploads_per_month: int | None = None


class PilotProfileOut(_ResponseModel):
    user_id: str
    email: str | None = None
    plan_code: str = "free_pilot"
    plan_status: str = "free_pilot"
    onboarding_step: int = 0
    onboarding_complete: bool = False
    quiet_hours_start: str = "21:00"
    quiet_hours_end: str = "08:00"
    email_opt_in: bool = True
    whatsapp_opt_in: bool = False
    gstin: str | None = None
    legal_name: str | None = None
    billing_address: str | None = None
    billing_state: str | None = None
    billing_postal_code: str | None = None
    razorpay_subscription_id: str | None = None
    plan: PlanOut | None = None
    usage: UsageOut | None = None
    support_email: str | None = None


class ProfileUpdate(_RequestModel):
    onboarding_step: int | None = Field(default=None, ge=0, le=3)
    onboarding_complete: bool | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    email_opt_in: bool | None = None
    whatsapp_opt_in: bool | None = None

    @field_validator("quiet_hours_start", "quiet_hours_end")
    @classmethod
    def _check_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not _HH_MM_RE.match(cleaned):
            raise ValueError("Use HH:MM in 24-hour time.")
        return cleaned

    @model_validator(mode="after")
    def _check_profile_update(self) -> ProfileUpdate:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        for field_name in (
            "onboarding_step",
            "onboarding_complete",
            "email_opt_in",
            "whatsapp_opt_in",
        ):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null.")
        return self


class BillingDetailsUpdate(_RequestModel):
    """GST invoice fields only. Card data is never accepted or stored."""

    gstin: str | None = Field(default=None, max_length=15)
    legal_name: str | None = Field(default=None, max_length=160)
    billing_address: str | None = Field(default=None, max_length=400)
    billing_state: str | None = Field(default=None, max_length=80)
    billing_postal_code: str | None = Field(default=None, max_length=10)

    @field_validator("gstin")
    @classmethod
    def _check_gstin(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().upper()
        if not cleaned:
            return None
        if not _GSTIN_RE.match(cleaned):
            raise ValueError("GSTIN must be a valid 15-character GST number.")
        return cleaned

    @model_validator(mode="after")
    def _check_billing_update(self) -> BillingDetailsUpdate:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        return self


class SubscriptionCreateRequest(_RequestModel):
    plan_code: Literal["family_monthly", "family_yearly"]


class SubscriptionOut(_ResponseModel):
    subscription_id: str
    plan_code: str
    status: str
    key_id: str | None = None
    short_url: str | None = None
    test_mode: bool = True
    message: str | None = None


class FeedbackRequest(_RequestModel):
    """Correction feedback. No user, member or document id is stored."""

    target_type: Literal["lab_value", "lab_flag", "medicine", "finding"]
    field: Literal["value", "flag", "name", "dosage", "frequency"] = "value"
    is_correct: bool
    corrected_value: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _check_feedback(self) -> FeedbackRequest:
        if not self.is_correct:
            text = (self.corrected_value or "").strip()
            if not text:
                raise ValueError("Please give the correction.")
            self.corrected_value = text
        else:
            self.corrected_value = None
        return self


class FeedbackResponse(_ResponseModel):
    recorded: bool = True


class WhatsAppOtpRequest(_RequestModel):
    phone: str = Field(min_length=8, max_length=16)
    family_id: str
    member_id: str

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, value: str) -> str:
        cleaned = re.sub(r"[\s-]+", "", value.strip())
        if not _PHONE_RE.match(cleaned):
            raise ValueError("Use an international phone number with country code.")
        return cleaned


class WhatsAppOtpResponse(_ResponseModel):
    sent: bool = True
    delivery: str = "whatsapp"
    expires_at: datetime


class WhatsAppVerifyRequest(_RequestModel):
    phone: str = Field(min_length=8, max_length=16)
    otp: str = Field(min_length=4, max_length=10)

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, value: str) -> str:
        cleaned = re.sub(r"[\s-]+", "", value.strip())
        if not _PHONE_RE.match(cleaned):
            raise ValueError("Use an international phone number with country code.")
        return cleaned


class WhatsAppLinkOut(_ResponseModel):
    id: str
    phone: str
    family_id: str
    member_id: str
    verified: bool = False
    created_at: datetime | None = None


# ---------------------------------------------------------------------------
# Sign-up OTP verification (email + mobile number)
# ---------------------------------------------------------------------------
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_signup_phone(value: str) -> str:
    cleaned = re.sub(r"[\s\-()]", "", value.strip())
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    digits = re.sub(r"\D", "", cleaned)
    if not cleaned.startswith("+") and len(digits) == 10 and digits[0] in "6789":
        digits = "91" + digits
    candidate = "+" + digits
    if not _PHONE_RE.match(candidate):
        raise ValueError("Enter a mobile number with country code, for example +91 98765 43210.")
    return candidate


class SignupOtpRequest(_RequestModel):
    email: str = Field(min_length=3, max_length=254)
    phone: str = Field(min_length=8, max_length=24)

    @field_validator("email")
    @classmethod
    def _check_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, value: str) -> str:
        return _normalize_signup_phone(value)


class SignupOtpRequestResponse(_ResponseModel):
    signup_id: str
    sent: bool = True
    expires_at: datetime
    email: str
    phone: str
    sms_required: bool = False
    resend_after_seconds: int = 60


class SignupOtpVerifyRequest(_RequestModel):
    signup_id: str = Field(min_length=1, max_length=64)
    email_code: str = Field(min_length=4, max_length=10)
    phone_code: str = Field(default="", max_length=10)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("email_code", "phone_code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        cleaned = re.sub(r"[\s-]+", "", value.strip())
        if not cleaned:
            return ""
        if not cleaned.isdigit():
            raise ValueError("Enter the numeric code.")
        return cleaned


class SignupOtpVerifyResponse(_ResponseModel):
    created: bool = True
    email: str
    phone: str
    needs_sign_in: bool = True


class ReminderOptOutRequest(_RequestModel):
    opted_out: bool


class ReminderSettingsUpdate(_RequestModel):
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    email_opt_in: bool | None = None
    whatsapp_opt_in: bool | None = None

    @field_validator("quiet_hours_start", "quiet_hours_end")
    @classmethod
    def _check_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not _HH_MM_RE.match(cleaned):
            raise ValueError("Use HH:MM in 24-hour time.")
        return cleaned

    @model_validator(mode="after")
    def _check_settings(self) -> ReminderSettingsUpdate:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        return self
