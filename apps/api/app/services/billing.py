"""Razorpay subscription helpers (test mode only)."""

from __future__ import annotations

import hashlib
import hmac
from typing import Any
from urllib.parse import urlparse

import httpx

from ..config import Settings
from ..errors import PaymentNotConfiguredError, PaymentProviderError


def verify_razorpay_signature(body: bytes, signature: str | None, secret: str) -> bool:
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


class RazorpayService:
    """Create test-mode subscriptions. Card data never touches this API."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport

    def _ensure_ready(self) -> None:
        if not self._settings.razorpay_test_mode:
            raise PaymentNotConfiguredError(
                "Razorpay is enabled for test mode only. Live payments are blocked."
            )
        if not self._settings.razorpay_payments_configured:
            raise PaymentNotConfiguredError("Razorpay keys are not configured on the API server.")

    async def create_subscription(
        self,
        *,
        plan_code: str,
        plan_row: dict[str, Any],
        profile: dict[str, Any],
    ) -> dict[str, Any]:
        self._ensure_ready()
        if plan_code == "family_monthly":
            plan_id = self._settings.razorpay_monthly_plan_id or str(
                plan_row.get("razorpay_plan_id") or ""
            )
            total_count = 12
        elif plan_code == "family_yearly":
            plan_id = self._settings.razorpay_yearly_plan_id or str(
                plan_row.get("razorpay_plan_id") or ""
            )
            total_count = 5
        else:
            raise PaymentNotConfiguredError("This plan does not need a payment.")
        if not plan_id:
            raise PaymentNotConfiguredError("The Razorpay plan id is not configured for this plan.")

        notes: dict[str, str] = {"plan_code": plan_code}
        for key in ("gstin", "legal_name", "billing_state"):
            value = profile.get(key)
            if isinstance(value, str) and value.strip():
                notes[key] = value.strip()[:120]
        payload = {
            "plan_id": plan_id,
            "customer_notify": 1,
            "total_count": total_count,
            "notes": notes,
        }
        url = f"{self._settings.razorpay_api_base.rstrip('/')}/subscriptions"
        try:
            async with httpx.AsyncClient(
                timeout=self._settings.supabase_timeout_seconds,
                transport=self._transport,
                auth=(self._settings.razorpay_key_id, self._settings.razorpay_key_secret),
            ) as client:
                response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            raise PaymentProviderError("Could not reach the payment provider. Try again.") from exc
        if response.status_code >= 400:
            raise PaymentProviderError(
                "The payment provider rejected the subscription request.",
                details={"upstream_status": response.status_code},
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise PaymentProviderError(
                "The payment provider returned an invalid response."
            ) from exc
        subscription_id = data.get("id") if isinstance(data, dict) else None
        if not isinstance(subscription_id, str) or not subscription_id:
            raise PaymentProviderError("The payment provider did not return a subscription id.")
        short_url = data.get("short_url")
        if isinstance(short_url, str) and short_url:
            parsed = urlparse(short_url)
            if parsed.scheme != "https" or not parsed.netloc:
                short_url = None
        else:
            short_url = None
        return {
            "subscription_id": subscription_id,
            "status": str(data.get("status") or "created"),
            "short_url": short_url,
            "test_mode": self._settings.razorpay_test_mode,
            "key_id": self._settings.razorpay_key_id,
        }
