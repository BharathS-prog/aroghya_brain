"""Provider fallback router with timeout, backoff, JSON repair and rule fallback."""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from ..agents.prompts import render_prompt
from ..config import Settings
from .base import (
    LLMInvalidJSONError,
    LLMProvider,
    LLMProviderError,
    schema_json,
)
from .gemini import GeminiProvider
from .groq import GroqProvider
from .ollama import OllamaProvider

logger = logging.getLogger(__name__)

PROVIDER_NAMES = ("gemini", "groq", "ollama")
FALLBACK_ORDER = ("groq", "ollama")
DEFAULT_BACKOFF = (1.0, 2.0, 4.0)

RuleFallback = Callable[[], BaseModel | dict[str, Any] | None | Awaitable[Any]]


@dataclass
class LLMResult:
    """Result of one router call."""

    data: BaseModel | None
    provider: str | None = None
    model: str | None = None
    mode: Literal["llm", "rule_fallback", "degraded"] = "degraded"
    errors: list[str] = field(default_factory=list)
    degraded: list[str] = field(default_factory=list)
    repair_attempts: int = 0


def build_providers(settings: Settings) -> dict[str, LLMProvider]:
    """Create providers that have real configuration. Missing ones are skipped.

    External providers (Gemini, Groq) send health text off the deployment, so
    they are only added when ``ALLOW_EXTERNAL_LLM=true``. The local Ollama
    provider stays allowed because it runs on the same host.
    """
    providers: dict[str, LLMProvider] = {}
    if settings.allow_external_llm and settings.gemini_configured:
        providers["gemini"] = GeminiProvider(settings.gemini_api_key, settings.gemini_model)
    if settings.allow_external_llm and settings.groq_configured:
        providers["groq"] = GroqProvider(settings.groq_api_key, settings.groq_model)
    if settings.ollama_configured:
        providers["ollama"] = OllamaProvider(settings.ollama_base_url, settings.ollama_model)
    return providers


def normalize_provider_name(name: str | None) -> str:
    value = (name or "").strip().lower()
    return value if value in PROVIDER_NAMES else "gemini"


class LLMRouter:
    """Try the primary provider, then fallback 1 (groq), then fallback 2 (ollama).

    Every provider call has a timeout (30 s by default). Transient failures are
    retried with exponential backoff 1 s, 2 s and 4 s. Invalid JSON gets up to
    two repair prompts. When every provider fails, the rule-based fallback runs;
    when that also fails the result is ``degraded`` with no data.
    """

    def __init__(
        self,
        settings: Settings,
        providers: dict[str, LLMProvider] | None = None,
        *,
        sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
        backoff: tuple[float, ...] = DEFAULT_BACKOFF,
        timeout: float | None = None,
        max_repairs: int | None = None,
    ) -> None:
        self._settings = settings
        self._providers = providers if providers is not None else build_providers(settings)
        self._sleep = sleep
        self._backoff = tuple(backoff)
        self._timeout = float(timeout if timeout is not None else settings.llm_timeout_seconds)
        self._max_repairs = int(
            max_repairs if max_repairs is not None else settings.llm_max_repairs
        )
        self._injected = providers is not None

        primary = normalize_provider_name(settings.llm_provider)
        order: list[str] = []
        for name in (primary, *FALLBACK_ORDER):
            if name not in order:
                order.append(name)
        self._ordered = order
        self._chain = [name for name in order if self._providers.get(name) is not None]
        self._missing = [name for name in order if self._providers.get(name) is None]
        self.sleep_calls: list[float] = []

    @property
    def provider_chain(self) -> list[str]:
        """Provider names that will be tried, in order."""
        return list(self._chain)

    @property
    def provider_order(self) -> list[str]:
        """Full planned order including providers that are not configured."""
        return list(self._ordered)

    @property
    def timeout(self) -> float:
        return self._timeout

    async def _pause(self, seconds: float) -> None:
        self.sleep_calls.append(seconds)
        await self._sleep(seconds)

    async def _call_once(
        self,
        provider: LLMProvider,
        prompt: str,
        schema: type[BaseModel],
        temperature: float,
        timeout: float,
    ) -> BaseModel:
        return await asyncio.wait_for(
            provider.complete(prompt, schema, temperature, timeout),
            timeout=timeout,
        )

    async def _call_with_backoff(
        self,
        provider: LLMProvider,
        prompt: str,
        schema: type[BaseModel],
        temperature: float,
        timeout: float,
    ) -> BaseModel:
        last_error: Exception | None = None
        attempts = len(self._backoff) + 1
        for attempt in range(attempts):
            try:
                return await self._call_once(provider, prompt, schema, temperature, timeout)
            except LLMInvalidJSONError:
                raise
            except Exception as exc:  # noqa: BLE001 - provider errors vary
                last_error = exc
                logger.debug(
                    "LLM provider %s attempt %s failed: %s",
                    provider.name,
                    attempt + 1,
                    exc,
                )
                if attempt < len(self._backoff):
                    await self._pause(self._backoff[attempt])
        raise LLMProviderError(
            f"{provider.name} failed after {attempts} attempts: {last_error}",
            provider=provider.name,
        ) from last_error

    async def complete(
        self,
        prompt: str,
        schema: type[BaseModel],
        temperature: float = 0.1,
        timeout: float | None = None,
        rule_fallback: RuleFallback | None = None,
    ) -> LLMResult:
        """Ask a provider for a validated model, with fallback and repair."""
        effective_timeout = float(timeout if timeout is not None else self._timeout)
        errors: list[str] = [f"{name}:not_configured" for name in self._missing]
        if self._injected:
            errors = []
        degraded: list[str] = []
        repair_attempts = 0

        for name in self._chain:
            provider = self._providers[name]
            try:
                data = await self._call_with_backoff(
                    provider, prompt, schema, temperature, effective_timeout
                )
                return LLMResult(
                    data=data,
                    provider=name,
                    model=provider.model,
                    mode="llm",
                    errors=errors,
                    degraded=degraded,
                    repair_attempts=repair_attempts,
                )
            except LLMInvalidJSONError as exc:
                raw = exc.raw_output
                reason = exc.reason
                errors.append(f"{name}:invalid_json: {reason[:300]}")
                for repair_index in range(1, self._max_repairs + 1):
                    repair_attempts += 1
                    repair_prompt = render_prompt(
                        "repair",
                        reason=reason,
                        raw_output=raw,
                        schema=schema_json(schema),
                        original_prompt=prompt,
                    )
                    try:
                        data = await self._call_with_backoff(
                            provider, repair_prompt, schema, temperature, effective_timeout
                        )
                        return LLMResult(
                            data=data,
                            provider=name,
                            model=provider.model,
                            mode="llm",
                            errors=errors,
                            degraded=degraded,
                            repair_attempts=repair_attempts,
                        )
                    except LLMInvalidJSONError as repair_exc:
                        raw = repair_exc.raw_output
                        reason = repair_exc.reason
                        errors.append(f"{name}:repair_{repair_index}:invalid_json: {reason[:300]}")
                    except Exception as repair_exc:  # noqa: BLE001
                        errors.append(f"{name}:repair_{repair_index}:failed: {repair_exc}")
                        break
                degraded.append(name)
                logger.warning(
                    "Provider %s returned invalid JSON after %s repair attempts",
                    name,
                    self._max_repairs,
                )
            except Exception as exc:  # noqa: BLE001 - provider errors vary
                errors.append(f"{name}:failed: {exc}")
                degraded.append(name)
                logger.warning("Provider %s failed: %s", name, exc)

        if rule_fallback is not None:
            try:
                data = rule_fallback()
                if inspect.isawaitable(data):
                    data = await data
                if data is not None:
                    if isinstance(data, dict):
                        data = schema.model_validate(data)
                    elif not isinstance(data, BaseModel):
                        data = schema.model_validate(data)
                    elif not isinstance(data, schema):
                        data = schema.model_validate(data.model_dump())
                    return LLMResult(
                        data=data,
                        provider="rule_based",
                        model=None,
                        mode="rule_fallback",
                        errors=errors,
                        degraded=degraded,
                        repair_attempts=repair_attempts,
                    )
                errors.append("rule_fallback:returned_none")
            except Exception as exc:  # noqa: BLE001 - fallback must not crash the agent
                errors.append(f"rule_fallback:failed: {exc}")
                logger.warning("Rule-based fallback failed: %s", exc)

        if "agent" not in degraded:
            degraded.append("agent")
        return LLMResult(
            data=None,
            provider=None,
            model=None,
            mode="degraded",
            errors=errors,
            degraded=degraded,
            repair_attempts=repair_attempts,
        )
