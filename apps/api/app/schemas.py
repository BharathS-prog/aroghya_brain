"""Pydantic request and response models (Pydantic v2)."""

from __future__ import annotations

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
        return self


class FamilyOut(_ResponseModel):
    id: str
    name: str
    primary_language: str = "en"
    created_by: str | None = None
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

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be empty.")
        return cleaned

    @field_validator("nickname")
    @classmethod
    def _strip_nickname(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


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

    @field_validator("display_name")
    @classmethod
    def _strip_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Display name cannot be empty.")
        return cleaned

    @field_validator("nickname")
    @classmethod
    def _strip_nickname(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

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
