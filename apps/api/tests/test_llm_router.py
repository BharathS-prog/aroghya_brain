"""LLM router tests: fallback chain, backoff, JSON repair and degraded mode."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from app.llm.base import LLMInvalidJSONError, LLMProviderError, parse_json_output
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider
from app.llm.ollama import OllamaProvider
from app.llm.router import LLMRouter
from tests.conftest import FakeLLMProvider, make_router, make_settings, noop_sleep

pytestmark = pytest.mark.anyio


class Answer(BaseModel):
    text: str
    score: int = 0


def test_router_default_chain_and_30s_timeout():
    settings = make_settings(llm_provider="gemini")
    router = make_router(
        settings,
        FakeLLMProvider("gemini"),
        FakeLLMProvider("groq"),
        FakeLLMProvider("ollama"),
    )
    assert router.provider_chain == ["gemini", "groq", "ollama"]
    assert router.timeout == 30.0


def test_llm_provider_setting_selects_the_primary():
    settings = make_settings(llm_provider="groq")
    router = make_router(
        settings,
        FakeLLMProvider("gemini"),
        FakeLLMProvider("groq"),
        FakeLLMProvider("ollama"),
    )
    assert router.provider_order == ["groq", "ollama"]
    assert router.provider_chain == ["groq", "ollama"]


async def test_primary_fails_and_fallback_groq_answers():
    gemini = FakeLLMProvider("gemini", responses=[LLMProviderError("gemini down")])
    groq = FakeLLMProvider("groq", responses=['{"text": "from groq", "score": 7}'])
    router = make_router(make_settings(), gemini, groq, FakeLLMProvider("ollama"))

    result = await router.complete("prompt", Answer, temperature=0.2)

    assert result.mode == "llm"
    assert result.provider == "groq"
    assert result.model == "fake-model"
    assert isinstance(result.data, Answer)
    assert result.data.text == "from groq"
    assert result.data.score == 7
    assert result.degraded == ["gemini"]
    assert len(gemini.calls) == 4  # initial call + retries after 1 s, 2 s and 4 s
    assert len(groq.calls) == 1
    assert router.sleep_calls == [1.0, 2.0, 4.0]
    assert gemini.calls[0]["timeout"] == 30.0
    assert gemini.calls[0]["temperature"] == 0.2
    assert gemini.calls[0]["schema"] is Answer


async def test_fallback_groq_fails_and_ollama_answers():
    gemini = FakeLLMProvider("gemini", responses=[LLMProviderError("gemini down")])
    groq = FakeLLMProvider("groq", responses=[LLMProviderError("groq down")])
    ollama = FakeLLMProvider("ollama", responses=['```json\n{"text": "local"}\n```'])
    router = make_router(make_settings(), gemini, groq, ollama)

    result = await router.complete("prompt", Answer)

    assert result.mode == "llm"
    assert result.provider == "ollama"
    assert result.data.text == "local"
    assert result.degraded == ["gemini", "groq"]
    assert router.sleep_calls == [1.0, 2.0, 4.0, 1.0, 2.0, 4.0]
    assert len(ollama.calls) == 1


async def test_backoff_stops_when_a_retry_succeeds():
    gemini = FakeLLMProvider(
        "gemini",
        responses=[
            LLMProviderError("try 1"),
            LLMProviderError("try 2"),
            '{"text": "third time"}',
        ],
    )
    router = make_router(make_settings(), gemini)

    result = await router.complete("prompt", Answer)

    assert result.provider == "gemini"
    assert result.data.text == "third time"
    assert router.sleep_calls == [1.0, 2.0]
    assert len(gemini.calls) == 3


async def test_first_invalid_json_is_repaired():
    gemini = FakeLLMProvider("gemini", responses=["not json at all", '{"text": "repaired"}'])
    router = make_router(make_settings(), gemini)

    result = await router.complete("extract this", Answer)

    assert result.mode == "llm"
    assert result.provider == "gemini"
    assert result.data.text == "repaired"
    assert result.repair_attempts == 1
    assert len(gemini.calls) == 2
    repair_prompt = gemini.calls[1]["prompt"]
    assert "not valid JSON" in repair_prompt
    assert "not json at all" in repair_prompt
    assert "extract this" in repair_prompt


async def test_second_invalid_json_after_repairs_marks_agent_degraded():
    gemini = FakeLLMProvider(
        "gemini",
        responses=["bad one", "bad two", "bad three"],
    )
    router = make_router(make_settings(), gemini)

    result = await router.complete("extract this", Answer)

    assert result.mode == "degraded"
    assert result.data is None
    assert result.repair_attempts == 2
    assert len(gemini.calls) == 3
    assert "gemini" in result.degraded
    assert "agent" in result.degraded


async def test_rule_fallback_runs_after_invalid_json_and_provider_failure():
    gemini = FakeLLMProvider("gemini", responses=["bad one", "bad two", "bad three"])
    router = make_router(make_settings(), gemini)

    result = await router.complete(
        "extract this",
        Answer,
        rule_fallback=lambda: Answer(text="rules", score=1),
    )

    assert result.mode == "rule_fallback"
    assert result.provider == "rule_based"
    assert result.data.text == "rules"
    assert result.repair_attempts == 2


async def test_rule_fallback_failure_marks_degraded():
    gemini = FakeLLMProvider("gemini", responses=["bad one", "bad two", "bad three"])

    def broken_fallback() -> None:
        raise ValueError("rules broken")

    router = make_router(make_settings(), gemini)
    result = await router.complete("extract this", Answer, rule_fallback=broken_fallback)

    assert result.mode == "degraded"
    assert result.data is None
    assert any("rule_fallback:failed" in error for error in result.errors)
    assert "agent" in result.degraded


async def test_invalid_json_moves_to_next_provider_before_rule_fallback():
    gemini = FakeLLMProvider("gemini", responses=["bad one", "bad two", "bad three"])
    groq = FakeLLMProvider("groq", responses=['{"text": "groq ok"}'])
    router = make_router(make_settings(), gemini, groq)

    result = await router.complete("extract this", Answer)

    assert result.provider == "groq"
    assert result.data.text == "groq ok"
    assert result.repair_attempts == 2
    assert result.degraded == ["gemini"]


async def test_provider_timeout_is_treated_as_failure(monkeypatch):
    async def no_timeout_wait(awaitable, timeout):
        awaitable.close()
        raise TimeoutError("timed out")

    monkeypatch.setattr("app.llm.router.asyncio.wait_for", no_timeout_wait)
    gemini = FakeLLMProvider("gemini", responses=['{"text": "never"}'])
    router = LLMRouter(
        make_settings(),
        {"gemini": gemini},
        sleep=noop_sleep,
        backoff=(0.0,),
    )

    result = await router.complete("prompt", Answer)

    assert result.mode == "degraded"
    assert any("timed out" in error for error in result.errors)


async def test_gemini_provider_sends_json_mode_request():
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": '{"text": "hello", "score": 3}'}]}}]
            },
        )

    provider = GeminiProvider("gem-key", "gemini-2.5-flash", transport=httpx.MockTransport(handler))
    result = await provider.complete("prompt", Answer, 0.3, 30.0)

    assert isinstance(result, Answer)
    assert result.text == "hello"
    request = captured[0]
    assert request.url.params["key"] == "gem-key"
    assert request.url.path.endswith("gemini-2.5-flash:generateContent")
    body = json.loads(request.content)
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["temperature"] == 0.3
    assert "Respond with one JSON object only" in body["contents"][0]["parts"][0]["text"]


async def test_groq_provider_sends_json_object_mode():
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"text": "from groq"}'}}]},
        )

    provider = GroqProvider(
        "groq-key", "llama-3.3-70b-versatile", transport=httpx.MockTransport(handler)
    )
    result = await provider.complete("prompt", Answer)

    assert result.text == "from groq"
    request = captured[0]
    assert request.headers["Authorization"] == "Bearer groq-key"
    body = json.loads(request.content)
    assert body["response_format"] == {"type": "json_object"}
    assert body["model"] == "llama-3.3-70b-versatile"


async def test_ollama_provider_sends_schema_format():
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"message": {"content": '{"text": "local"}'}})

    provider = OllamaProvider(
        "http://localhost:11434", "llama3.1:8b", transport=httpx.MockTransport(handler)
    )
    result = await provider.complete("prompt", Answer)

    assert result.text == "local"
    request = captured[0]
    assert request.url.path == "/api/chat"
    body = json.loads(request.content)
    assert body["format"] == Answer.model_json_schema()
    assert body["stream"] is False


async def test_provider_http_error_and_bad_json_errors():
    def http_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="upstream exploded")

    provider = GeminiProvider("k", "m", transport=httpx.MockTransport(http_error))
    with pytest.raises(LLMProviderError):
        await provider.complete("prompt", Answer)

    with pytest.raises(LLMInvalidJSONError):
        parse_json_output("[]", Answer)
    with pytest.raises(LLMInvalidJSONError):
        parse_json_output('{"score": 1}', Answer)
