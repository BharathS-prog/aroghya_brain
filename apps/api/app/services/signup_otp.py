"""Sign-up OTP delivery: Brevo email and Twilio Verify SMS.

Brevo's free plan sends up to 300 emails a day with no end date. Twilio Verify
trial gives 40 free checks for 30 days and sends only to verified numbers.
A paid Twilio account keeps Verify active without trial limits. Both senders
stay off until their keys are set.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from ..config import Settings

logger = logging.getLogger(__name__)


class SignupEmailSender(Protocol):
    configured: bool

    async def send_code(self, to: str, code: str, ttl_minutes: int) -> bool: ...


class SignupPhoneVerifier(Protocol):
    configured: bool

    async def start(self, phone: str) -> bool: ...

    async def check(self, phone: str, code: str) -> bool: ...


class BrevoEmailSender:
    """Send a 6-digit email code through the Brevo transactional API."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    @property
    def configured(self) -> bool:
        return self._settings.brevo_configured

    async def send_code(self, to: str, code: str, ttl_minutes: int) -> bool:
        if not self.configured or not to:
            return False
        payload = {
            "sender": {
                "name": self._settings.brevo_sender_name or "Arogya Brain",
                "email": self._settings.brevo_sender_email,
            },
            "to": [{"email": to}],
            "subject": "Your Arogya Brain verification code",
            "textContent": (
                f"Your Arogya Brain email verification code is {code}.\n"
                f"It expires in {max(1, ttl_minutes)} minutes.\n\n"
                "If you did not ask for this code, ignore this email."
            ),
        }
        headers = {
            "api-key": self._settings.brevo_api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            async with httpx.AsyncClient(
                base_url=self._settings.brevo_api_base.rstrip("/"),
                timeout=self._settings.otp_provider_timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post("/smtp/email", headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.warning("Brevo OTP email failed: %s", type(exc).__name__)
            return False
        if response.status_code >= 300:
            logger.warning("Brevo OTP email returned HTTP %s", response.status_code)
            return False
        return True


class TwilioVerifyClient:
    """Send and check a mobile code through Twilio Verify."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    @property
    def configured(self) -> bool:
        return self._settings.twilio_verify_configured

    def _url(self, action: str) -> str:
        service = quote(self._settings.twilio_verify_service_sid, safe="")
        return f"{self._settings.twilio_verify_base.rstrip('/')}/Services/{service}/{action}"

    def _auth(self) -> httpx.BasicAuth:
        return httpx.BasicAuth(
            self._settings.twilio_account_sid,
            self._settings.twilio_auth_token,
        )

    async def _post(self, action: str, data: dict[str, str]) -> httpx.Response | None:
        try:
            async with httpx.AsyncClient(
                timeout=self._settings.otp_provider_timeout_seconds,
                transport=self._transport,
            ) as client:
                return await client.post(self._url(action), data=data, auth=self._auth())
        except httpx.HTTPError as exc:
            logger.warning("Twilio Verify request failed: %s", type(exc).__name__)
            return None

    async def start(self, phone: str) -> bool:
        if not self.configured or not phone:
            return False
        response = await self._post("Verifications", {"To": phone, "Channel": "sms"})
        if response is None:
            return False
        if response.status_code >= 300:
            logger.warning("Twilio Verify start returned HTTP %s", response.status_code)
            return False
        try:
            status = str(response.json().get("status") or "")
        except ValueError:
            return False
        return status in {"pending", "approved"}

    async def check(self, phone: str, code: str) -> bool:
        if not self.configured or not phone or not code:
            return False
        response = await self._post(
            "VerificationCheck",
            {"To": phone, "Code": code.strip()},
        )
        if response is None or response.status_code >= 300:
            if response is not None:
                logger.warning("Twilio Verify check returned HTTP %s", response.status_code)
            return False
        try:
            data: Any = response.json()
        except ValueError:
            return False
        return isinstance(data, dict) and data.get("status") == "approved"
