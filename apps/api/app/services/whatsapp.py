"""WhatsApp Business Cloud API helpers: signatures, OTP and messages.

Sending needs WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID. The upload
and reminder features also sit behind feature flags that default to off.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from typing import Any

import httpx

from ..config import Settings


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(otp: str) -> str:
    return hashlib.sha256(otp.strip().encode("utf-8")).hexdigest()


def normalize_phone(value: str) -> str:
    return re.sub(r"[^\d+]", "", value or "").strip()


def whatsapp_digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def verify_whatsapp_signature(body: bytes, header: str | None, app_secret: str) -> bool:
    """Verify the X-Hub-Signature-256 HMAC from the WhatsApp Cloud API."""
    if not app_secret or not header:
        return False
    provided = header.strip()
    if provided.startswith("sha256="):
        provided = provided[len("sha256=") :]
    expected = hmac.new(app_secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided)


def parse_incoming_media(payload: Any) -> list[dict[str, str]]:
    """Return supported image/PDF messages from a Cloud API webhook payload."""
    messages: list[dict[str, str]] = []
    if not isinstance(payload, dict):
        return messages
    supported_images = {"image/jpeg", "image/png", "image/webp"}
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            value = change.get("value") if isinstance(change, dict) else None
            if not isinstance(value, dict):
                continue
            for message in value.get("messages") or []:
                if not isinstance(message, dict):
                    continue
                sender = str(message.get("from") or "").strip()
                msg_type = message.get("type")
                media: dict[str, Any] | None = None
                filename = "whatsapp-report"
                if msg_type == "image" and isinstance(message.get("image"), dict):
                    media = message["image"]
                    filename = f"{filename}.jpg"
                elif msg_type == "document" and isinstance(message.get("document"), dict):
                    media = message["document"]
                    filename = str(media.get("filename") or filename)
                if not media:
                    continue
                mime_type = str(media.get("mime_type") or "").split(";")[0].strip().lower()
                if mime_type not in supported_images and mime_type != "application/pdf":
                    continue
                media_id = str(media.get("id") or "").strip()
                if not sender or not media_id:
                    continue
                if not filename.lower().endswith((".pdf", ".jpg", ".jpeg", ".png", ".webp")):
                    extension = ".pdf" if mime_type == "application/pdf" else ".jpg"
                    filename = f"{filename}{extension}"
                messages.append(
                    {
                        "from": sender,
                        "media_id": media_id,
                        "mime_type": mime_type,
                        "filename": filename[:200],
                    }
                )
    return messages


class WhatsAppClient:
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
        return self._settings.whatsapp_configured

    def _url(self, path: str) -> str:
        return f"{self._settings.whatsapp_api_base.rstrip('/')}/{path.lstrip('/')}"

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._settings.whatsapp_access_token}",
            "Content-Type": "application/json",
        }

    async def _post_message(self, payload: dict[str, Any]) -> bool:
        if not self.configured:
            return False
        url = self._url(f"{self._settings.whatsapp_phone_number_id}/messages")
        try:
            async with httpx.AsyncClient(
                timeout=self._settings.supabase_timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(url, json=payload, headers=self._headers())
        except httpx.HTTPError:
            return False
        return response.status_code < 400

    async def send_text(self, to: str, body: str) -> bool:
        return await self._post_message(
            {
                "messaging_product": "whatsapp",
                "to": whatsapp_digits(to),
                "type": "text",
                "text": {"body": body[:4000]},
            }
        )

    async def send_template(
        self,
        to: str,
        template_name: str,
        *,
        language: str = "en",
        body_parameters: list[str] | None = None,
    ) -> bool:
        parameters = [
            {"type": "text", "text": str(value)[:500]} for value in (body_parameters or [])
        ]
        template: dict[str, Any] = {"name": template_name, "language": {"code": language}}
        if parameters:
            template["components"] = [{"type": "body", "parameters": parameters}]
        return await self._post_message(
            {
                "messaging_product": "whatsapp",
                "to": whatsapp_digits(to),
                "type": "template",
                "template": template,
            }
        )

    async def download_media(self, media_id: str) -> tuple[bytes, str | None] | None:
        if not self.configured:
            return None
        headers = {"Authorization": f"Bearer {self._settings.whatsapp_access_token}"}
        try:
            async with httpx.AsyncClient(
                timeout=self._settings.supabase_timeout_seconds,
                transport=self._transport,
            ) as client:
                meta = await client.get(self._url(media_id), headers=headers)
                if meta.status_code >= 400:
                    return None
                data = meta.json()
                url = data.get("url") if isinstance(data, dict) else None
                if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                    return None
                media = await client.get(url, headers=headers)
        except (httpx.HTTPError, ValueError):
            return None
        if media.status_code >= 400:
            return None
        mime = str(media.headers.get("content-type") or "").split(";")[0].strip().lower() or None
        return media.content, mime
