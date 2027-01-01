"""Shared fixtures: mocked Supabase gateway and signed JWT tokens."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.deps import (
    get_admin_gateway,
    get_auth_account_creator,
    get_auth_admin,
    get_public_gateway,
    get_supabase,
)
from app.errors import DatabaseError, StorageError
from app.llm.base import LLMProviderError, parse_json_output
from app.llm.router import LLMRouter
from app.main import create_app
from app.rate_limit import limiter

TEST_JWT_SECRET = "test-jwt-secret-for-hs256-signing-0123456789"

FAMILY_ID = "f0000000-0000-4000-8000-000000000001"
OTHER_FAMILY_ID = "f0000000-0000-4000-8000-000000000002"
MEMBER_APPA = "a0000000-0000-4000-8000-000000000001"
MEMBER_AMMA = "a0000000-0000-4000-8000-000000000002"
MEMBER_PAATTI = "a0000000-0000-4000-8000-000000000003"
MEMBER_ARJUN = "a0000000-0000-4000-8000-000000000004"
OTHER_MEMBER = "a0000000-0000-4000-8000-000000000099"

OWNER_ID = "d0000000-0000-4000-8000-000000000001"
VIEWER_ID = "d0000000-0000-4000-8000-000000000002"
EDITOR_ID = "d0000000-0000-4000-8000-000000000003"
OUTSIDER_ID = "d0000000-0000-4000-8000-000000000004"


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "app_env": "test",
        "log_level": "WARNING",
        "supabase_url": "https://test-project.supabase.co",
        "supabase_anon_key": "test-anon-key",
        "supabase_jwt_secret": TEST_JWT_SECRET,
        "supabase_jwt_audience": "authenticated",
        "max_upload_bytes": 10_000_000,
        "ocr_languages": "eng+tam",
    }
    values.update(overrides)
    return Settings(**values)


def make_token(
    user_id: str,
    *,
    secret: str = TEST_JWT_SECRET,
    audience: str = "authenticated",
    role: str = "authenticated",
    expires_delta: int = 3600,
    email: str | None = None,
) -> str:
    issued_at = int(time.time())
    payload = {
        "sub": user_id,
        "aud": audience,
        "role": role,
        "iat": issued_at,
        "exp": issued_at + expires_delta,
        "email": email or f"{user_id}@test.local",
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def auth_header(user_id: str, **kwargs: Any) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(user_id, **kwargs)}"}


def unit_vector(index: int = 0, dimensions: int = 384) -> list[float]:
    vector = [0.0] * dimensions
    vector[index] = 1.0
    return vector


def _parse_vector(value: Any) -> list[float]:
    if isinstance(value, (list, tuple)):
        return [float(item) for item in value]
    if isinstance(value, str):
        cleaned = value.strip().strip("[]{}")
        if not cleaned:
            return []
        parts = cleaned.split(",")
        return [float(part) for part in parts if part.strip()]
    return []


def _cosine_similarity(first: list[float], second: list[float]) -> float:
    if not first or len(first) != len(second):
        return 0.0
    dot = sum(a * b for a, b in zip(first, second, strict=True))
    first_norm = sum(a * a for a in first) ** 0.5
    second_norm = sum(b * b for b in second) ** 0.5
    if first_norm == 0.0 or second_norm == 0.0:
        return 0.0
    return dot / (first_norm * second_norm)


class FakeEmbeddings:
    """Deterministic embedder for RAG tests (default query = first unit axis)."""

    def __init__(
        self,
        *,
        query_vector: list[float] | None = None,
        passage_vector: list[float] | None = None,
    ) -> None:
        self.query_vector = list(query_vector or unit_vector(0))
        self.passage_vector = list(passage_vector or unit_vector(0))
        self.query_calls: list[str] = []
        self.passage_calls: list[list[str]] = []
        self.model_name = "fake-e5"
        self.dimensions = len(self.query_vector)

    async def embed_query(self, text: str) -> list[float]:
        self.query_calls.append(text)
        return list(self.query_vector)

    async def embed_passages(self, texts: Any) -> list[list[float]]:
        items = list(texts)
        self.passage_calls.append(items)
        return [list(self.passage_vector) for _ in items]


class FakeSupabaseGateway:
    """In-memory stand-in for SupabaseGateway (PostgREST + Storage)."""

    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.storage: dict[tuple[str, str], tuple[bytes, str]] = {}
        self.uploads: list[dict[str, Any]] = []
        self.signed_url_requests: list[tuple[str, str, int]] = []
        self.deleted_objects: list[tuple[str, str]] = []
        self.rpc_calls: list[tuple[str, dict[str, Any]]] = []
        self.deleted_auth_users: list[str] = []
        self.created_auth_users: list[dict[str, Any]] = []
        self.current_user_id: str | None = None

    def add(self, table: str, **row: Any) -> dict[str, Any]:
        data = dict(row)
        data.setdefault("id", str(uuid.uuid4()))
        data.setdefault("created_at", now_iso())
        data.setdefault("updated_at", now_iso())
        self.tables[table].append(data)
        return dict(data)

    @staticmethod
    def _matches(row: dict[str, Any], eq: dict[str, Any] | None) -> bool:
        for column, value in (eq or {}).items():
            if value is None:
                if row.get(column) is not None:
                    return False
            elif str(row.get(column)) != str(value):
                return False
        return True

    async def select(
        self,
        table: str,
        *,
        columns: str = "*",
        eq: dict[str, Any] | None = None,
        in_: dict[str, list[Any]] | None = None,
        order: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        rows = [dict(row) for row in self.tables.get(table, []) if self._matches(row, eq)]
        for column, values in (in_ or {}).items():
            wanted = {str(value) for value in values}
            rows = [row for row in rows if str(row.get(column)) in wanted]
        if order:
            field, _, direction = order.partition(".")
            rows.sort(key=lambda row: str(row.get(field) or ""), reverse=direction == "desc")
        if limit is not None:
            rows = rows[:limit]
        if columns != "*":
            requested = [col.strip() for col in columns.split(",") if col.strip()]
            rows = [{key: row[key] for key in requested if key in row} for row in rows]
        return rows

    async def insert(
        self,
        table: str,
        rows: dict[str, Any] | list[dict[str, Any]],
        *,
        returning: bool = True,
    ) -> list[dict[str, Any]]:
        payload = rows if isinstance(rows, list) else [rows]
        created: list[dict[str, Any]] = []
        for raw in payload:
            row = dict(raw)
            if table == "family_users":
                duplicate = next(
                    (
                        existing
                        for existing in self.tables[table]
                        if existing.get("family_id") == row.get("family_id")
                        and existing.get("user_id") == row.get("user_id")
                    ),
                    None,
                )
                if duplicate is not None:
                    raise DatabaseError("duplicate family_user", upstream_status=409)
            if "id" not in row or not row["id"]:
                row["id"] = str(uuid.uuid4())
            row.setdefault("created_at", now_iso())
            row.setdefault("updated_at", now_iso())
            self.tables[table].append(row)
            created.append(dict(row))
        return created if returning else []

    async def update(
        self,
        table: str,
        patch: dict[str, Any],
        *,
        eq: dict[str, Any],
    ) -> list[dict[str, Any]]:
        if not eq:
            raise DatabaseError("Refusing to update without a filter.")
        updated: list[dict[str, Any]] = []
        for row in self.tables.get(table, []):
            if self._matches(row, eq):
                row.update(patch)
                row["updated_at"] = now_iso()
                updated.append(dict(row))
        return updated

    async def delete(self, table: str, *, eq: dict[str, Any]) -> list[dict[str, Any]]:
        if not eq:
            raise DatabaseError("Refusing to delete without a filter.")
        kept: list[dict[str, Any]] = []
        deleted: list[dict[str, Any]] = []
        for row in self.tables.get(table, []):
            if self._matches(row, eq):
                deleted.append(dict(row))
            else:
                kept.append(row)
        self.tables[table] = kept
        if table == "families":
            for row in deleted:
                family_id = row.get("id")
                for child, child_rows in list(self.tables.items()):
                    if child == "families":
                        continue
                    self.tables[child] = [
                        item for item in child_rows if item.get("family_id") != family_id
                    ]
        return deleted

    async def rpc(self, function: str, params: dict[str, Any]) -> Any:
        from app.errors import DatabaseError as _DatabaseError

        self.rpc_calls.append((function, dict(params)))
        if function == "match_knowledge":
            query = _parse_vector(params.get("p_query_embedding"))
            try:
                limit = max(1, min(int(params.get("p_match_count", 5)), 50))
            except (TypeError, ValueError):
                limit = 5
            scored: list[dict[str, Any]] = []
            for chunk in self.tables.get("knowledge_chunks", []):
                vector = _parse_vector(chunk.get("embedding"))
                scored.append(
                    {
                        "chunk_id": chunk.get("chunk_id"),
                        "source": chunk.get("source", ""),
                        "title": chunk.get("title", ""),
                        "category": chunk.get("category", ""),
                        "content": chunk.get("content", ""),
                        "similarity": _cosine_similarity(query, vector),
                    }
                )
            scored.sort(key=lambda item: float(item["similarity"]), reverse=True)
            return scored[:limit]
        if function == "get_emergency_summary":
            return self._get_emergency_summary(params)
        if function == "review_document_extraction":
            return self._review_document_extraction(params)
        if function == "redeem_invite_code":
            return self._redeem_invite_code(params)
        if function != "save_document_extraction":
            raise _DatabaseError(f"Unknown RPC function: {function}")
        family_id = params.get("p_family_id")
        member_id = params.get("p_member_id")
        document_id = params.get("p_document_id")
        document = next(
            (
                row
                for row in self.tables.get("documents", [])
                if row.get("id") == document_id
                and row.get("family_id") == family_id
                and row.get("member_id") == member_id
            ),
            None,
        )
        if document is None:
            raise _DatabaseError("document_not_found")
        lab_rows = params.get("p_lab_results") or []
        medicine_rows = params.get("p_medications") or []
        allowed_flags = {
            "low",
            "normal",
            "borderline",
            "high",
            "critical",
            "critical_low",
            "critical_high",
            "unknown",
        }
        # Validate every row before writing any row (one transaction).
        for row in lab_rows:
            if row.get("value_numeric") is None and not row.get("value_text"):
                raise _DatabaseError("lab_results_value_present")
            if row.get("flag", "unknown") not in allowed_flags:
                raise _DatabaseError("lab_results_flag_check")
            if not row.get("test_name"):
                raise _DatabaseError("lab_results_test_name_length")
        for row in medicine_rows:
            if not row.get("name"):
                raise _DatabaseError("medications_name_length")
        # Re-extracting the same document replaces only unconfirmed rows.
        for table in ("lab_results", "medications"):
            self.tables[table] = [
                row
                for row in self.tables.get(table, [])
                if not (
                    row.get("document_id") == document_id
                    and row.get("family_id") == family_id
                    and row.get("member_id") == member_id
                    and not bool(row.get("confirmed_by_user", False))
                )
            ]
        for row in lab_rows:
            self.add(
                "lab_results",
                family_id=family_id,
                member_id=member_id,
                document_id=document_id,
                test_name=row.get("test_name"),
                test_code=row.get("test_code"),
                value_numeric=row.get("value_numeric"),
                value_text=row.get("value_text"),
                unit=row.get("unit"),
                reference_low=row.get("reference_low"),
                reference_high=row.get("reference_high"),
                reference_text=row.get("reference_text"),
                flag=row.get("flag", "unknown"),
                measured_at=row.get("measured_at"),
                confirmed_by_user=False,
            )
        for row in medicine_rows:
            self.add(
                "medications",
                family_id=family_id,
                member_id=member_id,
                document_id=document_id,
                name=row.get("name"),
                dosage=row.get("dosage"),
                frequency=row.get("frequency"),
                route=row.get("route", "oral"),
                purpose=row.get("purpose"),
                prescriber=row.get("prescriber"),
                start_date=row.get("start_date"),
                end_date=row.get("end_date"),
                is_active=row.get("is_active", True),
                confirmed_by_user=False,
            )
        return {"lab_results": len(lab_rows), "medications": len(medicine_rows)}

    def _review_document_extraction(self, params: dict[str, Any]) -> dict[str, Any]:
        family_id = params.get("p_family_id")
        member_id = params.get("p_member_id")
        document_id = params.get("p_document_id")
        document = next(
            (
                row
                for row in self.tables.get("documents", [])
                if row.get("id") == document_id
                and row.get("family_id") == family_id
                and row.get("member_id") == member_id
            ),
            None,
        )
        if document is None:
            raise DatabaseError("document_not_found")
        confirm = bool(params.get("p_confirm"))
        lab_updates = params.get("p_lab_results") or []
        med_updates = params.get("p_medications") or []
        allowed_flags = {
            "low",
            "normal",
            "borderline",
            "high",
            "critical",
            "critical_low",
            "critical_high",
            "unknown",
        }
        lab_rows = {str(row.get("id")): row for row in self.tables.get("lab_results", [])}
        med_rows = {str(row.get("id")): row for row in self.tables.get("medications", [])}
        # Validate every row before writing any row (one transaction).
        for item in lab_updates:
            row = lab_rows.get(str(item.get("id")))
            if (
                row is None
                or row.get("document_id") != document_id
                or row.get("family_id") != family_id
                or row.get("member_id") != member_id
            ):
                raise DatabaseError("lab_result_not_found")
            if item.get("value_numeric") is None and not item.get("value_text"):
                raise DatabaseError("lab_results_value_present")
            if item.get("flag", "unknown") not in allowed_flags:
                raise DatabaseError("lab_results_flag_check")
            if not item.get("test_name"):
                raise DatabaseError("lab_results_test_name_length")
        for item in med_updates:
            row = med_rows.get(str(item.get("id")))
            if (
                row is None
                or row.get("document_id") != document_id
                or row.get("family_id") != family_id
                or row.get("member_id") != member_id
            ):
                raise DatabaseError("medication_not_found")
            if not item.get("name"):
                raise DatabaseError("medications_name_length")
            start_date = item.get("start_date")
            end_date = item.get("end_date")
            if start_date and end_date and str(end_date) < str(start_date):
                raise DatabaseError("medications_date_order")
        lab_fields = (
            "test_name",
            "test_code",
            "value_numeric",
            "value_text",
            "unit",
            "reference_low",
            "reference_high",
            "reference_text",
            "flag",
            "measured_at",
        )
        med_fields = (
            "name",
            "dosage",
            "frequency",
            "route",
            "purpose",
            "prescriber",
            "start_date",
            "end_date",
            "is_active",
        )
        for item in lab_updates:
            row = lab_rows[str(item.get("id"))]
            for field in lab_fields:
                if field in item:
                    row[field] = item[field]
            row["flag"] = row.get("flag") or "unknown"
            if confirm:
                row["confirmed_by_user"] = True
            row["updated_at"] = now_iso()
        for item in med_updates:
            row = med_rows[str(item.get("id"))]
            for field in med_fields:
                if field in item:
                    row[field] = item[field]
            row["route"] = row.get("route") or "oral"
            if row.get("is_active") is None:
                row["is_active"] = True
            if confirm:
                row["confirmed_by_user"] = True
            row["updated_at"] = now_iso()
        if confirm:
            for table in ("lab_results", "medications"):
                for row in self.tables.get(table, []):
                    if (
                        row.get("document_id") == document_id
                        and row.get("family_id") == family_id
                        and row.get("member_id") == member_id
                    ):
                        row["confirmed_by_user"] = True
            document["status"] = "reviewed"
            document["updated_at"] = now_iso()
        return {
            "lab_results": len(lab_updates),
            "medications": len(med_updates),
            "confirmed": confirm,
            "document_status": document.get("status"),
        }

    def _get_emergency_summary(self, params: dict[str, Any]) -> dict[str, Any] | None:
        token_hash = params.get("p_token_hash")
        link = next(
            (
                row
                for row in self.tables.get("emergency_share_links", [])
                if row.get("token_hash") == token_hash
            ),
            None,
        )
        if link is None:
            return None
        self.add(
            "emergency_access_logs",
            link_id=link.get("id"),
            family_id=link.get("family_id"),
            accessed_at=now_iso(),
            ip_address=params.get("p_ip"),
            user_agent=params.get("p_user_agent"),
        )
        if link.get("revoked_at"):
            return None
        try:
            expires = datetime.fromisoformat(str(link.get("expires_at")).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        if expires <= datetime.now(UTC):
            return None
        member = next(
            (
                row
                for row in self.tables.get("family_members", [])
                if row.get("id") == link.get("member_id")
                and row.get("family_id") == link.get("family_id")
            ),
            None,
        )
        if member is None:
            return None
        today = datetime.now(UTC).date().isoformat()
        medicines: list[dict[str, Any]] = []
        for med in self.tables.get("medications", []):
            if med.get("member_id") != member.get("id"):
                continue
            if med.get("family_id") != member.get("family_id"):
                continue
            if med.get("is_active") is False:
                continue
            end_date = med.get("end_date")
            if end_date is not None and str(end_date)[:10] < today:
                continue
            medicines.append(
                {
                    "name": med.get("name"),
                    "dosage": med.get("dosage"),
                    "frequency": med.get("frequency"),
                }
            )
        medicines.sort(key=lambda item: str(item.get("name") or "").lower())
        age: int | None = None
        dob = member.get("date_of_birth")
        if dob:
            try:
                born = date.fromisoformat(str(dob)[:10])
                reference = datetime.now(UTC).date()
                age = (
                    reference.year
                    - born.year
                    - ((reference.month, reference.day) < (born.month, born.day))
                )
            except ValueError:
                age = None
        contact_name = member.get("emergency_contact_name")
        contact_phone = member.get("emergency_contact_phone")
        return {
            "name": str(member.get("display_name") or "Family member"),
            "age": age,
            "blood_group": member.get("blood_group"),
            "allergies": list(member.get("allergies") or []),
            "conditions": list(member.get("conditions") or []),
            "active_medicines": medicines,
            "emergency_contact": {
                "name": contact_name,
                "phone": contact_phone,
            },
            "preferred_language": member.get("preferred_language") or "en",
            "generated_at": now_iso(),
        }

    def _redeem_invite_code(self, params: dict[str, Any]) -> dict[str, Any]:
        user_id = self.current_user_id
        if not user_id:
            return {"ok": False, "error": "not_authenticated", "message": "Sign in first."}
        code = str(params.get("p_code") or "").strip().upper()
        if not code:
            return {"ok": False, "error": "invite_invalid", "message": "Enter a code."}
        if any(row.get("user_id") == user_id for row in self.tables.get("pilot_profiles", [])):
            return {
                "ok": False,
                "error": "already_enrolled",
                "message": "This account already has a pilot plan.",
            }
        invite = next(
            (row for row in self.tables.get("invite_codes", []) if row.get("code") == code),
            None,
        )
        if invite is None or not invite.get("is_active", True):
            return {
                "ok": False,
                "error": "invite_invalid",
                "message": "This invite code is not valid.",
            }
        raw_expiry = invite.get("expires_at")
        if raw_expiry:
            expiry = (
                raw_expiry
                if isinstance(raw_expiry, datetime)
                else datetime.fromisoformat(str(raw_expiry).replace("Z", "+00:00"))
            )
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=UTC)
            if expiry < datetime.now(UTC):
                return {
                    "ok": False,
                    "error": "invite_expired",
                    "message": "This invite code has expired.",
                }
        if int(invite.get("uses") or 0) >= int(invite.get("max_uses") or 0):
            return {
                "ok": False,
                "error": "invite_used",
                "message": "This invite code has reached its limit.",
            }
        invite["uses"] = int(invite.get("uses") or 0) + 1
        plan_code = str(invite.get("plan_code") or "free_pilot")
        self.tables.setdefault("pilot_profiles", []).append(
            {
                "user_id": user_id,
                "email": f"{user_id}@test.local",
                "plan_code": plan_code,
                "plan_status": "free_pilot" if plan_code == "free_pilot" else "pending_payment",
                "onboarding_step": 0,
                "onboarding_complete": False,
                "quiet_hours_start": "21:00",
                "quiet_hours_end": "08:00",
                "email_opt_in": True,
                "whatsapp_opt_in": False,
                "created_at": now_iso(),
                "updated_at": now_iso(),
            }
        )
        return {"ok": True, "plan_code": plan_code, "invite_code": code}

    async def upload_object(
        self,
        bucket: str,
        path: str,
        data: bytes,
        content_type: str,
    ) -> None:
        key = (bucket, path)
        if key in self.storage:
            raise StorageError("The object already exists.", details={"status": 409})
        self.storage[key] = (data, content_type)
        self.uploads.append(
            {
                "bucket": bucket,
                "path": path,
                "content_type": content_type,
                "size": len(data),
            }
        )

    async def create_signed_url(self, bucket: str, path: str, expires_in: int) -> str:
        if (bucket, path) not in self.storage:
            raise StorageError("The object does not exist.")
        self.signed_url_requests.append((bucket, path, expires_in))
        return (
            f"https://test-project.supabase.co/storage/v1/object/sign/"
            f"{bucket}/{path}?token=fake-token&expires={expires_in}"
        )

    async def delete_object(self, bucket: str, path: str) -> None:
        self.storage.pop((bucket, path), None)
        self.deleted_objects.append((bucket, path))


class FakeLLMProvider:
    """Scripted LLM provider for tests. Each response can be a JSON string,
    dict, Pydantic model, Exception or callable(prompt, schema).
    """

    def __init__(
        self,
        name: str = "gemini",
        model: str = "fake-model",
        responses: list[Any] | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self.responses: list[Any] = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self,
        prompt: str,
        schema: type,
        temperature: float = 0.1,
        timeout: float = 30.0,
    ):
        self.calls.append(
            {
                "prompt": prompt,
                "schema": schema,
                "temperature": temperature,
                "timeout": timeout,
            }
        )
        if not self.responses:
            raise LLMProviderError("no scripted LLM response", provider=self.name)
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if callable(item) and not isinstance(item, type):
            item = item(prompt, schema)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, str):
            return parse_json_output(item, schema, provider=self.name)
        if isinstance(item, schema):
            return item
        if isinstance(item, dict):
            return schema.model_validate(item)
        return item


async def noop_sleep(seconds: float) -> None:
    return None


def make_router(
    settings: Settings,
    *providers: FakeLLMProvider,
    max_repairs: int | None = None,
) -> LLMRouter:
    return LLMRouter(
        settings,
        {provider.name: provider for provider in providers},
        sleep=noop_sleep,
        max_repairs=max_repairs,
    )


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def fake_gateway() -> FakeSupabaseGateway:
    gateway = FakeSupabaseGateway()
    gateway.add(
        "families",
        id=FAMILY_ID,
        name="The Krishnamurthy Family",
        primary_language="ta",
        created_by=OWNER_ID,
    )
    gateway.add(
        "families",
        id=OTHER_FAMILY_ID,
        name="Another Family",
        primary_language="en",
        created_by=None,
    )
    gateway.add("family_users", family_id=FAMILY_ID, user_id=OWNER_ID, role="owner")
    gateway.add("family_users", family_id=FAMILY_ID, user_id=VIEWER_ID, role="viewer")
    gateway.add("family_users", family_id=FAMILY_ID, user_id=EDITOR_ID, role="editor")
    gateway.add(
        "family_members",
        id=MEMBER_APPA,
        family_id=FAMILY_ID,
        display_name="Krishnamurthy R",
        nickname="Appa",
        relation="father",
        date_of_birth="1968-03-12",
        gender="male",
        blood_group="B+",
        height_cm=168.0,
        weight_kg=78.5,
        conditions=["type_2_diabetes", "hypertension"],
        allergies=["penicillin"],
        family_history=["father_stroke"],
        preferred_language="ta",
    )
    gateway.add(
        "family_members",
        id=MEMBER_AMMA,
        family_id=FAMILY_ID,
        display_name="Lakshmi K",
        nickname="Amma",
        relation="mother",
        date_of_birth="1972-08-25",
        gender="female",
        blood_group="O+",
        height_cm=156.0,
        weight_kg=66.0,
        conditions=["hypothyroidism"],
        allergies=[],
        family_history=[],
        preferred_language="ta",
    )
    gateway.add(
        "family_members",
        id=OTHER_MEMBER,
        family_id=OTHER_FAMILY_ID,
        display_name="Other Person",
        nickname=None,
        relation="other",
        date_of_birth=None,
        gender=None,
        blood_group=None,
        height_cm=None,
        weight_kg=None,
        conditions=[],
        allergies=[],
        family_history=[],
        preferred_language="en",
    )
    return gateway


@pytest.fixture
def test_settings() -> Settings:
    return make_settings()


@pytest.fixture
def api_app(test_settings, fake_gateway):
    application = create_app(test_settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.dependency_overrides[get_public_gateway] = lambda: fake_gateway
    application.dependency_overrides[get_admin_gateway] = lambda: fake_gateway

    async def _fake_admin_delete(user_id: str) -> None:
        fake_gateway.deleted_auth_users.append(user_id)

    async def _fake_account_creator(email: str, password: str, phone: str) -> dict[str, Any]:
        if any(
            row.get("email") == email or row.get("phone") == phone
            for row in fake_gateway.created_auth_users
        ):
            raise DatabaseError("account already exists", upstream_status=422)
        account = {"id": str(uuid.uuid4()), "email": email, "phone": phone}
        fake_gateway.created_auth_users.append(account)
        return account

    application.dependency_overrides[get_auth_admin] = lambda: _fake_admin_delete
    application.dependency_overrides[get_auth_account_creator] = (
        lambda: _fake_account_creator
    )
    return application


@pytest.fixture
def client(api_app):
    with TestClient(api_app, raise_server_exceptions=False) as test_client:
        yield test_client
