"""Zero-cost LLM fallback chain: Gemini free tier -> Groq free tier -> Ollama.

The chain is tried in order. A provider with no key is skipped. Every failure is
recorded so the caller can mark degraded providers in the graph state.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx

from .config import Settings

logger = logging.getLogger(__name__)

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"


class LLMUnavailableError(RuntimeError):
    """Raised when every provider in the fallback chain fails."""

    def __init__(self, attempts: list[str]) -> None:
        self.attempts = attempts
        super().__init__("All LLM providers failed: " + "; ".join(attempts))


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    degraded: list[str] = field(default_factory=list)


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def generate(self, system_prompt: str, user_prompt: str) -> LLMResult:
        settings = self._settings
        attempts: list[str] = []
        degraded: list[str] = []

        timeout = httpx.Timeout(settings.llm_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout) as client:
            if settings.gemini_api_key:
                try:
                    text = await self._call_gemini(client, system_prompt, user_prompt)
                    return LLMResult(
                        text=text,
                        provider="gemini",
                        model=settings.gemini_model,
                        degraded=degraded,
                    )
                except Exception as exc:  # noqa: BLE001 - fallback chain must continue
                    logger.warning("Gemini failed: %s", exc)
                    attempts.append(f"gemini: {exc}")
                    degraded.append("gemini")
            else:
                degraded.append("gemini:not_configured")

            if settings.groq_api_key:
                try:
                    text = await self._call_groq(client, system_prompt, user_prompt)
                    return LLMResult(
                        text=text,
                        provider="groq",
                        model=settings.groq_model,
                        degraded=degraded,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Groq failed: %s", exc)
                    attempts.append(f"groq: {exc}")
                    degraded.append("groq")
            else:
                degraded.append("groq:not_configured")

            if settings.ollama_base_url:
                try:
                    text = await self._call_ollama(client, system_prompt, user_prompt)
                    return LLMResult(
                        text=text,
                        provider="ollama",
                        model=settings.ollama_model,
                        degraded=degraded,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Ollama failed: %s", exc)
                    attempts.append(f"ollama: {exc}")
                    degraded.append("ollama")
            else:
                degraded.append("ollama:not_configured")

        raise LLMUnavailableError(attempts or ["no provider configured"])

    async def _call_gemini(self, client: httpx.AsyncClient, system_prompt: str, user_prompt: str) -> str:
        settings = self._settings
        url = GEMINI_ENDPOINT.format(model=settings.gemini_model)
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 512},
        }
        response = await client.post(url, params={"key": settings.gemini_api_key}, json=payload)
        response.raise_for_status()
        data = response.json()
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts).strip()
        if not text:
            raise ValueError("empty Gemini response")
        return text

    async def _call_groq(self, client: httpx.AsyncClient, system_prompt: str, user_prompt: str) -> str:
        settings = self._settings
        payload = {
            "model": settings.groq_model,
            "temperature": 0.2,
            "max_tokens": 512,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Authorization": f"Bearer {settings.groq_api_key}"}
        response = await client.post(GROQ_ENDPOINT, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        text = (data["choices"][0]["message"]["content"] or "").strip()
        if not text:
            raise ValueError("empty Groq response")
        return text

    async def _call_ollama(self, client: httpx.AsyncClient, system_prompt: str, user_prompt: str) -> str:
        settings = self._settings
        url = settings.ollama_base_url.rstrip("/") + "/api/chat"
        payload = {
            "model": settings.ollama_model,
            "stream": False,
            "options": {"temperature": 0.2},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        response = await client.post(url, json=payload)
        response.raise_for_status()
        data = response.json()
        text = (data.get("message", {}).get("content") or "").strip()
        if not text:
            raise ValueError("empty Ollama response")
        return text
