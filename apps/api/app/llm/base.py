"""Provider protocol, errors and strict JSON parsing for LLM output."""

from __future__ import annotations

import json
import re
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ValidationError


class LLMError(Exception):
    """Base error for the LLM layer."""


class LLMProviderError(LLMError):
    """A provider call failed (network, HTTP status or empty response)."""

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        status_code: int | None = None,
    ) -> None:
        self.provider = provider
        self.status_code = status_code
        super().__init__(message)


class LLMInvalidJSONError(LLMError):
    """The provider answered, but the text is not valid JSON for the schema."""

    def __init__(
        self,
        message: str,
        *,
        raw_output: str,
        reason: str,
        provider: str = "",
    ) -> None:
        self.raw_output = raw_output
        self.reason = reason
        self.provider = provider
        super().__init__(message)


@runtime_checkable
class LLMProvider(Protocol):
    """One LLM backend that returns a validated Pydantic model."""

    name: str
    model: str

    async def complete(
        self,
        prompt: str,
        schema: type[BaseModel],
        temperature: float = 0.1,
        timeout: float = 30.0,
    ) -> BaseModel: ...


_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def schema_json(schema: type[BaseModel]) -> str:
    """Compact JSON schema text for prompts and repair messages."""
    return json.dumps(schema.model_json_schema(), ensure_ascii=False)


def build_schema_prompt(prompt: str, schema: type[BaseModel]) -> str:
    """Add the required JSON schema to a prompt for JSON-mode providers."""
    return (
        f"{prompt}\n\n"
        "Respond with one JSON object only. It must match this JSON schema:\n"
        f"{schema_json(schema)}"
    )


def _loads_candidate(text: str) -> tuple[object, str | None]:
    candidates = [text]
    fence = _FENCE_RE.search(text)
    if fence:
        candidates.insert(0, fence.group(1).strip())
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    last_error: str | None = None
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        try:
            return json.loads(candidate), None
        except json.JSONDecodeError as exc:
            last_error = f"{exc.msg} at line {exc.lineno} column {exc.colno}"
    return None, last_error or "the output is not JSON"


def parse_json_output(
    text: str,
    schema: type[BaseModel],
    *,
    provider: str = "",
) -> BaseModel:
    """Parse model text as JSON and validate it against ``schema``."""
    raw = (text or "").strip()
    if not raw:
        raise LLMInvalidJSONError(
            "The LLM returned an empty response.",
            raw_output="",
            reason="empty response",
            provider=provider,
        )

    data, error = _loads_candidate(raw)
    if error is not None:
        raise LLMInvalidJSONError(
            f"The LLM output is not valid JSON: {error}",
            raw_output=raw,
            reason=error,
            provider=provider,
        )
    if not isinstance(data, dict):
        reason = "the top-level JSON value must be an object"
        raise LLMInvalidJSONError(
            f"The LLM output is not valid: {reason}.",
            raw_output=raw,
            reason=reason,
            provider=provider,
        )
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        reason = str(exc)[:1200]
        raise LLMInvalidJSONError(
            "The LLM output does not match the required schema.",
            raw_output=raw,
            reason=reason,
            provider=provider,
        ) from exc
