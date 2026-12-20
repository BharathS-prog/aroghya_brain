"""Local Ollama provider with JSON-schema structured output."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import BaseModel

from .base import LLMProviderError, build_schema_prompt, parse_json_output


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "llama3.1:8b",
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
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
            "stream": False,
            "format": schema.model_json_schema(),
            "options": {"temperature": temperature},
            "messages": [
                {
                    "role": "system",
                    "content": "You return only valid JSON. Never add markdown or comments.",
                },
                {"role": "user", "content": build_schema_prompt(prompt, schema)},
            ],
        }
        url = f"{self._base_url}/api/chat"
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            raise LLMProviderError(f"Ollama request failed: {exc}", provider=self.name) from exc

        if response.status_code >= 400:
            raise LLMProviderError(
                f"Ollama returned HTTP {response.status_code}: {response.text[:300]}",
                provider=self.name,
                status_code=response.status_code,
            )
        try:
            data = response.json()
            text = str(data.get("message", {}).get("content") or "").strip()
        except (ValueError, AttributeError, TypeError) as exc:
            raise LLMProviderError(
                "Ollama returned an unexpected response shape.", provider=self.name
            ) from exc
        if not text:
            raise LLMProviderError("Ollama returned an empty response.", provider=self.name)
        return parse_json_output(text, schema, provider=self.name)
