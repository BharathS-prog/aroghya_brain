"""Supabase persistence for the AI engine over PostgREST (Phase 2).

The engine talks to Supabase with plain httpx REST calls and the service role
key (server side only). No vendor SDK is needed. If Supabase is not configured
(or still holds the placeholder values from .env.example), create_store()
returns None and the API degrades instead of failing.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import httpx

from .config import Settings
from .embeddings import pack_embedding

logger = logging.getLogger(__name__)


class StoreError(RuntimeError):
    """A Supabase REST call failed."""

    def __init__(self, message: str, status_code: int | None = None, detail: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.detail = detail


def is_placeholder(value: str) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return True
    if text.startswith("your-") or "your-project-ref" in text:
        return True
    return text in {"changeme", "none", "null", "replace-me"}


class SupabaseStore:
    """Thin PostgREST client for the tables used by the AI engine."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        base_url = settings.supabase_url.rstrip("/")
        key = settings.supabase_service_role_key
        headers = {
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers=headers,
            timeout=httpx.Timeout(settings.supabase_timeout_seconds),
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: Any = None,
        prefer: str | None = None,
    ) -> Any:
        headers = {"Prefer": prefer} if prefer else None
        try:
            response = await self._client.request(
                method, path, params=params, json=json, headers=headers
            )
        except httpx.HTTPError as exc:
            raise StoreError(f"Supabase request failed: {exc}") from exc

        if response.status_code >= 400:
            detail = response.text[:500]
            raise StoreError(
                f"Supabase {method} {path} returned {response.status_code}: {detail}",
                status_code=response.status_code,
                detail=detail,
            )
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            return None

    # -- documents ---------------------------------------------------------
    async def insert_document(self, row: dict[str, Any]) -> dict[str, Any]:
        data = await self._request(
            "POST", "/rest/v1/documents", json=row, prefer="return=representation"
        )
        if isinstance(data, list) and data:
            return data[0]
        if isinstance(data, dict):
            return data
        raise StoreError("Supabase did not return the inserted document row")

    async def update_document(self, document_id: str, patch: dict[str, Any]) -> list[dict[str, Any]]:
        return await self.update_rows("documents", {"id": document_id}, patch)

    # -- generic table helpers ---------------------------------------------
    async def insert_rows(self, table: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not rows:
            return []
        data = await self._request(
            "POST", f"/rest/v1/{table}", json=rows, prefer="return=representation"
        )
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return [data]
        return []

    async def update_rows(
        self,
        table: str,
        filters: dict[str, str],
        patch: dict[str, Any],
    ) -> list[dict[str, Any]]:
        params = {key: f"eq.{quote(str(value), safe='')}" for key, value in filters.items()}
        data = await self._request(
            "PATCH",
            f"/rest/v1/{table}",
            params=params,
            json=patch,
            prefer="return=representation",
        )
        return data if isinstance(data, list) else []

    # -- agent runs --------------------------------------------------------
    async def insert_agent_run(self, row: dict[str, Any]) -> dict[str, Any]:
        data = await self._request(
            "POST", "/rest/v1/agent_runs", json=row, prefer="return=representation"
        )
        if isinstance(data, list) and data:
            return data[0]
        if isinstance(data, dict):
            return data
        raise StoreError("Supabase did not return the inserted agent_run row")

    async def update_agent_run(self, run_id: str, patch: dict[str, Any]) -> list[dict[str, Any]]:
        return await self.update_rows("agent_runs", {"run_id": run_id}, patch)

    # -- vector memory -----------------------------------------------------
    async def match_memory(
        self,
        *,
        family_id: str,
        query_embedding: list[float],
        member_id: str | None = None,
        match_count: int = 5,
    ) -> list[dict[str, Any]]:
        payload = {
            "p_family_id": family_id,
            "p_query_embedding": pack_embedding(query_embedding),
            "p_member_id": member_id,
            "p_match_count": match_count,
        }
        data = await self._request("POST", "/rest/v1/rpc/match_memory", json=payload)
        return data if isinstance(data, list) else []


def create_store(
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SupabaseStore | None:
    """Build a store when real Supabase credentials are configured."""
    if is_placeholder(settings.supabase_url) or is_placeholder(settings.supabase_service_role_key):
        return None
    if not settings.supabase_url.startswith(("http://", "https://")):
        logger.warning("SUPABASE_URL does not look like an http(s) URL; persistence disabled")
        return None
    return SupabaseStore(settings, transport=transport)
