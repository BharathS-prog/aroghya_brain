"""Authentication, Supabase client and family-access dependencies."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, Any

import jwt
from fastapi import Depends, Request

from .config import Settings, get_settings
from .errors import AuthError, ForbiddenError, NotFoundError, SupabaseNotConfiguredError
from .supabase import SupabaseGateway, build_gateway, create_auth_user, delete_auth_user

AuthAdmin = Callable[[str], Awaitable[None]]
AuthAccountCreator = Callable[..., Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class AuthUser:
    id: str
    email: str | None
    role: str
    token: str
    claims: dict[str, Any] = field(default_factory=dict)


def _is_placeholder(value: str) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return True
    if text.startswith("your-") or "your-project-ref" in text:
        return True
    return text in {"changeme", "none", "null", "replace-me"}


def _decode_token(token: str, settings: Settings) -> dict[str, Any]:
    audience = settings.supabase_jwt_audience
    options = {"require": ["exp", "sub"]}

    if not _is_placeholder(settings.supabase_jwt_secret):
        try:
            return jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience=audience,
                options=options,
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthError("Authentication token has expired.") from exc
        except jwt.PyJWTError as exc:
            raise AuthError("Invalid authentication token.") from exc

    if settings.supabase_configured:
        try:
            header = jwt.get_unverified_header(token)
            algorithm = header.get("alg")
            if algorithm not in {"RS256", "ES256"}:
                raise AuthError("Invalid authentication token.")
            jwks_url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
            jwk_client = jwt.PyJWKClient(jwks_url, cache_keys=True)
            signing_key = jwk_client.get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=[algorithm],
                audience=audience,
                options=options,
            )
        except AuthError:
            raise
        except jwt.ExpiredSignatureError as exc:
            raise AuthError("Authentication token has expired.") from exc
        except Exception as exc:  # noqa: BLE001 - JWKS and JWT errors vary
            raise AuthError("Invalid authentication token.") from exc

    raise AuthError(
        "JWT verification is not configured on the server.",
        status_code=503,
        code="AUTH_NOT_CONFIGURED",
    )


def verify_token(token: str, settings: Settings) -> AuthUser:
    """Verify a Supabase access token and return the signed-in user."""
    if not token or not token.strip():
        raise AuthError("Missing authentication token.")
    claims = _decode_token(token.strip(), settings)
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise AuthError("Authentication token has no subject.")
    role = claims.get("role")
    if role is not None and role != "authenticated":
        raise AuthError("A user token is required for this API.")
    email = claims.get("email")
    return AuthUser(
        id=subject,
        email=email if isinstance(email, str) else None,
        role=str(role or "authenticated"),
        token=token.strip(),
        claims=claims,
    )


async def get_current_user(request: Request) -> AuthUser:
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        raise AuthError("Missing bearer token.")
    token = header.split(" ", 1)[1].strip()
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return verify_token(token, settings)


async def get_supabase(
    request: Request,
    user: Annotated[AuthUser, Depends(get_current_user)],
) -> SupabaseGateway:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return build_gateway(settings, user.token)


async def get_public_gateway(request: Request) -> SupabaseGateway:
    """Gateway for the public emergency link: anon key, no user token."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    return build_gateway(settings, settings.supabase_anon_key)


async def get_admin_gateway(request: Request) -> SupabaseGateway:
    """Service-role gateway for webhooks, invite redemption and admin metrics.

    It bypasses RLS, so only server-side trusted flows may use it. The key is
    never sent to a browser.
    """
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.supabase_service_configured:
        raise SupabaseNotConfiguredError(
            "This server flow needs SUPABASE_SERVICE_ROLE_KEY on the API server."
        )
    return build_gateway(settings, settings.supabase_service_role_key)


def is_admin_user(user: AuthUser, settings: Settings) -> bool:
    """True only for configured admin emails or user ids."""
    if user.id in settings.admin_user_id_set:
        return True
    email = (user.email or "").strip().lower()
    return bool(email and email in settings.admin_email_set)


async def require_admin_user(
    request: Request,
    user: Annotated[AuthUser, Depends(get_current_user)],
) -> AuthUser:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not is_admin_user(user, settings):
        raise ForbiddenError("Admin access is required.")
    return user


async def get_auth_admin(request: Request) -> AuthAdmin:
    """Return a callable that deletes one Supabase Auth user.

    Account deletion uses the service role key on the server only. If the key
    is not configured the endpoint returns 503 instead of pretending to delete.
    """
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.supabase_service_configured:
        raise SupabaseNotConfiguredError(
            "Account deletion needs SUPABASE_SERVICE_ROLE_KEY on the API server."
        )

    async def _delete_auth_user(user_id: str) -> None:
        await delete_auth_user(settings, user_id)

    return _delete_auth_user


async def get_auth_account_creator(request: Request) -> AuthAccountCreator:
    """Return a callable that creates one confirmed Supabase Auth user."""
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if not settings.supabase_service_configured:
        raise SupabaseNotConfiguredError(
            "Sign-up needs SUPABASE_SERVICE_ROLE_KEY on the API server."
        )

    async def _create_account(email: str, password: str, phone: str) -> dict[str, Any]:
        return await create_auth_user(
            settings,
            email=email,
            password=password,
            phone=phone,
        )

    return _create_account


async def get_family_role(gateway: SupabaseGateway, family_id: str, user_id: str) -> str | None:
    """Return the user's role in the family, or None when there is no access."""
    rows = await gateway.select(
        "family_users",
        columns="role",
        eq={"family_id": family_id, "user_id": user_id},
        limit=1,
    )
    if rows:
        return str(rows[0].get("role") or "") or None
    # Backwards-compatible fallback for a family created before family_users.
    owners = await gateway.select(
        "families",
        columns="id",
        eq={"id": family_id, "created_by": user_id},
        limit=1,
    )
    return "owner" if owners else None


async def require_family_role(
    gateway: SupabaseGateway,
    user: AuthUser,
    family_id: str,
    *,
    write: bool = False,
    owner: bool = False,
) -> str:
    """Check family access. Viewers are read-only; owner routes need the owner."""
    role = await get_family_role(gateway, family_id, user.id)
    if role is None:
        raise NotFoundError("Family not found.")
    if owner and role != "owner":
        raise ForbiddenError("Only a family owner can do this.")
    if write and role == "viewer":
        raise ForbiddenError("Viewers have read-only access.")
    return role
