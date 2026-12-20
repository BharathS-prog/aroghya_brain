"""Groq free-tier provider with OpenAI-compatible JSON-mode output."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import BaseModel

from .base import LLMProviderError, build_schema_prompt, parse_json_output

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"


class GroqProvider:
    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str = "llama-3.3-70b-versatile",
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
            "model": self.model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": "You return only valid JSON. Never add markdown or comments.",
                },
                {"role": "user", "content": build_schema_prompt(prompt, schema)},
            ],
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(GROQ_ENDPOINT, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"Groq request failed: {exc}", provider=self.name) from exc

        if response.status_code >= 400:
            raise LLMProviderError(
                f"Groq returned HTTP {response.status_code}: {response.text[:300]}",
                provider=self.name,
                status_code=response.status_code,
            )
        try:
            data = response.json()
            text = str(data["choices"][0]["message"]["content"] or "").strip()
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMProviderError(
                "Groq returned an unexpected response shape.", provider=self.name
            ) from exc
        if not text:
            raise LLMProviderError("Groq returned an empty response.", provider=self.name)
        return parse_json_output(text, schema, provider=self.name)
