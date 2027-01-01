"""Small Supabase REST client that always authenticates as the signed-in user.

PostgREST and Storage calls carry the user's access token, so Row Level
Security (RLS) and Storage policies apply to every query and upload.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from .config import Settings
from .errors import (
    AuthError,
    DatabaseError,
    ForbiddenError,
    StorageError,
    SupabaseNotConfiguredError,
    ValidationAppError,
)


def _pg_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if any(char in text for char in ',()" \\'):
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return text


def build_gateway(
    settings: Settings,
    token: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SupabaseGateway:
    if not settings.supabase_configured:
        raise SupabaseNotConfiguredError()
    return SupabaseGateway(settings, token, transport=transport)


async def delete_auth_user(
    settings: Settings,
    user_id: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Delete one Supabase Auth user with the server-side service role key.

    A 404 response counts as success so repeated delete calls are safe.
    """
    if not settings.supabase_service_configured:
        raise SupabaseNotConfiguredError(
            "Account deletion needs SUPABASE_SERVICE_ROLE_KEY on the API server."
        )
    base_url = settings.supabase_url.rstrip("/")
    safe_user_id = quote(user_id, safe="")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
    }
    try:
        async with httpx.AsyncClient(
            timeout=settings.supabase_timeout_seconds,
            transport=transport,
        ) as client:
            response = await client.delete(
                f"{base_url}/auth/v1/admin/users/{safe_user_id}",
                headers=headers,
            )
    except httpx.HTTPError as exc:
        raise DatabaseError(f"Supabase auth request failed: {exc}") from exc
    if response.status_code in {200, 204, 404}:
        return
    raise DatabaseError(
        f"Supabase auth delete returned {response.status_code}: {response.text[:300]}",
        upstream_status=response.status_code,
    )


async def create_auth_user(
    settings: Settings,
    *,
    email: str,
    password: str,
    phone: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Create one confirmed Supabase Auth user with the service role key."""
    if not settings.supabase_service_configured:
        raise SupabaseNotConfiguredError(
            "Sign-up needs SUPABASE_SERVICE_ROLE_KEY on the API server."
        )
    base_url = settings.supabase_url.rstrip("/")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "email": email,
        "password": password,
        "phone": phone,
        "email_confirm": True,
        "phone_confirm": True,
    }
    try:
        async with httpx.AsyncClient(
            timeout=settings.supabase_timeout_seconds,
            transport=transport,
        ) as client:
            response = await client.post(
                f"{base_url}/auth/v1/admin/users",
                headers=headers,
                json=payload,
            )
    except httpx.HTTPError as exc:
        raise DatabaseError(
            "Could not create the account. Try again.",
            details={"reason": "account_create_failed"},
        ) from exc
    if response.status_code in {200, 201}:
        data = response.json()
        if isinstance(data, dict) and data.get("id"):
            return data
        raise DatabaseError(
            "Could not create the account. Try again.",
            details={"reason": "account_create_failed"},
        )
    lowered = response.text.lower()
    if response.status_code in {400, 409, 422} and any(
        marker in lowered for marker in ("already", "exists", "registered")
    ):
        raise ValidationAppError(
            "An account with this email or mobile already exists. Sign in instead.",
            details={"reason": "account_exists"},
        )
    raise DatabaseError(
        "Could not create the account. Try again.",
        upstream_status=response.status_code,
        details={"reason": "account_create_failed"},
    )


class SupabaseGateway:
    """Async PostgREST and Storage client for one user token."""

    def __init__(
        self,
        settings: Settings,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = settings.supabase_url.rstrip("/")
        self._apikey = settings.supabase_anon_key
        self._token = token
        self._timeout = settings.supabase_timeout_seconds
        self._transport = transport

    # -- low level ---------------------------------------------------------
    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self._apikey,
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
        if extra:
            headers.update(extra)
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        content: bytes | None = None,
        extra_headers: dict[str, str] | None = None,
        error_cls: type[Exception] = DatabaseError,
    ) -> httpx.Response:
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                response = await client.request(
                    method,
                    path,
                    params=params,
                    json=json_body,
                    content=content,
                    headers=self._headers(extra_headers),
                )
        except httpx.HTTPError as exc:
            raise error_cls(f"Supabase request failed: {exc}") from exc

        if response.status_code >= 400:
            detail = response.text[:500]
            if response.status_code == 401:
                raise AuthError("The access token was rejected by Supabase.")
            if response.status_code == 403:
                raise ForbiddenError("The database policy denied this action.")
            if error_cls is StorageError:
                raise StorageError(
                    f"Supabase {method} {path} returned {response.status_code}: {detail}",
                    details={"upstream_status": response.status_code},
                )
            raise DatabaseError(
                f"Supabase {method} {path} returned {response.status_code}: {detail}",
                upstream_status=response.status_code,
                details={"upstream_status": response.status_code},
            )
        return response

    @staticmethod
    def _json(
        response: httpx.Response,
        error_cls: type[DatabaseError] | type[StorageError] = DatabaseError,
    ) -> Any:
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise error_cls("Supabase returned a response that is not JSON.") from exc

    @staticmethod
    def _filter_params(
        *,
        columns: str = "*",
        eq: dict[str, Any] | None = None,
        in_: dict[str, list[Any]] | None = None,
        order: str | None = None,
        limit: int | None = None,
    ) -> dict[str, str]:
        params: dict[str, str] = {"select": columns}
        for column, value in (eq or {}).items():
            params[column] = "is.null" if value is None else f"eq.{_pg_value(value)}"
        for column, values in (in_ or {}).items():
            joined = ",".join(_pg_value(value) for value in values)
            params[column] = f"in.({joined})"
        if order:
            params["order"] = order
        if limit is not None:
            params["limit"] = str(limit)
        return params

    # -- PostgREST table helpers ------------------------------------------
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
        params = self._filter_params(columns=columns, eq=eq, in_=in_, order=order, limit=limit)
        response = await self._request("GET", f"/rest/v1/{table}", params=params)
        data = self._json(response)
        return data if isinstance(data, list) else []

    async def insert(
        self,
        table: str,
        rows: dict[str, Any] | list[dict[str, Any]],
        *,
        returning: bool = True,
    ) -> list[dict[str, Any]]:
        payload = rows if isinstance(rows, list) else [rows]
        response = await self._request(
            "POST",
            f"/rest/v1/{table}",
            json_body=payload,
            extra_headers={
                "Content-Type": "application/json",
                "Prefer": "return=representation" if returning else "return=minimal",
            },
        )
        if not returning:
            return []
        data = self._json(response)
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return [data]
        return []

    async def update(
        self,
        table: str,
        patch: dict[str, Any],
        *,
        eq: dict[str, Any],
    ) -> list[dict[str, Any]]:
        if not eq:
            raise DatabaseError("Refusing to update without a filter.")
        params = self._filter_params(columns="*", eq=eq)
        params.pop("select", None)
        response = await self._request(
            "PATCH",
            f"/rest/v1/{table}",
            params=params,
            json_body=patch,
            extra_headers={
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
        )
        data = self._json(response)
        return data if isinstance(data, list) else []

    async def delete(self, table: str, *, eq: dict[str, Any]) -> list[dict[str, Any]]:
        if not eq:
            raise DatabaseError("Refusing to delete without a filter.")
        params = self._filter_params(eq=eq)
        params.pop("select", None)
        response = await self._request(
            "DELETE",
            f"/rest/v1/{table}",
            params=params,
            extra_headers={"Prefer": "return=representation"},
        )
        data = self._json(response)
        return data if isinstance(data, list) else []

    # -- PostgREST RPC -----------------------------------------------------
    async def rpc(self, function: str, params: dict[str, Any]) -> Any:
        """Call a Postgres function through PostgREST."""
        safe_name = quote(function, safe="_-.")
        response = await self._request(
            "POST",
            f"/rest/v1/rpc/{safe_name}",
            json_body=params,
            extra_headers={"Content-Type": "application/json"},
        )
        return self._json(response)

    # -- Storage -----------------------------------------------------------
    async def upload_object(
        self,
        bucket: str,
        path: str,
        data: bytes,
        content_type: str,
    ) -> None:
        safe_path = quote(path, safe="/-._~")
        await self._request(
            "POST",
            f"/storage/v1/object/{bucket}/{safe_path}",
            content=data,
            extra_headers={
                "Content-Type": content_type,
                "x-upsert": "false",
            },
            error_cls=StorageError,
        )

    async def create_signed_url(self, bucket: str, path: str, expires_in: int) -> str:
        safe_path = quote(path, safe="/-._~")
        response = await self._request(
            "POST",
            f"/storage/v1/object/sign/{bucket}/{safe_path}",
            json_body={"expiresIn": expires_in},
            extra_headers={"Content-Type": "application/json"},
            error_cls=StorageError,
        )
        data = self._json(response, StorageError)
        signed = None
        if isinstance(data, dict):
            signed = data.get("signedURL") or data.get("signedUrl") or data.get("signed_url")
        if not isinstance(signed, str) or not signed:
            raise StorageError("Supabase did not return a signed URL.")
        if signed.startswith(("http://", "https://")):
            return signed
        if signed.startswith("/storage/v1/"):
            return f"{self._base_url}{signed}"
        if signed.startswith("/object/"):
            return f"{self._base_url}/storage/v1{signed}"
        return f"{self._base_url}/storage/v1/{signed.lstrip('/')}"

    async def delete_object(self, bucket: str, path: str) -> None:
        safe_path = quote(path, safe="/-._~")
        try:
            await self._request(
                "DELETE",
                f"/storage/v1/object/{bucket}/{safe_path}",
                error_cls=StorageError,
            )
        except StorageError as exc:
            # A missing object already counts as deleted, so retries are safe.
            if isinstance(exc.details, dict) and exc.details.get("upstream_status") == 404:
                return
            raise
