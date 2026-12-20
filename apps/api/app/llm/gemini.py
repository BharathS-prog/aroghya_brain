"""Google Gemini free-tier provider with JSON-mode output."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import BaseModel

from .base import LLMProviderError, build_schema_prompt, parse_json_output

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self._transport = transport

    async def complete(
        self,
        prompt: str,
        schema: type[BaseModel],
        temperature: float = 0.1,
        timeout: float = 30.0,
    ) -> BaseModel:
        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": build_schema_prompt(prompt, schema)}],
                }
            ],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
            },
        }
        url = GEMINI_ENDPOINT.format(model=self.model)
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(url, params={"key": self._api_key}, json=payload)
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"Gemini request failed: {exc}", provider=self.name) from exc

        if response.status_code >= 400:
            raise LLMProviderError(
                f"Gemini returned HTTP {response.status_code}: {response.text[:300]}",
                provider=self.name,
                status_code=response.status_code,
            )
        try:
            data = response.json()
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(str(part.get("text", "")) for part in parts).strip()
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(
                "Gemini returned an unexpected response shape.", provider=self.name
            ) from exc
        if not text:
            raise LLMProviderError("Gemini returned an empty response.", provider=self.name)
        return parse_json_output(text, schema, provider=self.name)
