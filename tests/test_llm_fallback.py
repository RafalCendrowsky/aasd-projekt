import asyncio

import httpx
import pytest

from skillpath.adapters.llm.openai_compatible import (
    OpenAICompatibleLLM,
    ProviderEntry,
)
from skillpath.domain.errors import LLMUnavailableError
from skillpath.ports.llm import LLMRequest


def request() -> LLMRequest:
    return LLMRequest(
        action="interest",
        system_prompt="system",
        user_prompt="user",
    )


def success_response() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 0,
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": '{"ok": true}',
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 1,
                "completion_tokens": 1,
                "total_tokens": 2,
            },
        },
    )


def entry(name: str) -> ProviderEntry:
    return ProviderEntry(
        provider=name,
        model=f"{name}-model",
        base_url=f"https://{name}.example/v1",
        api_key="test-key",
    )


def test_fallback_to_second_provider_after_rate_limit():
    seen: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == "first.example":
            return httpx.Response(429, text="rate limited")
        return success_response()

    async def scenario():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        llm = OpenAICompatibleLLM(
            [entry("first"), entry("second")],
            max_concurrency=2,
            backoff_seconds=0,
            client=client,
        )
        try:
            return await llm.complete(request())
        finally:
            await client.aclose()

    assert asyncio.run(scenario()) == '{"ok": true}'
    assert seen == ["first.example", "second.example"]


def test_all_providers_failing_raises():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    async def scenario():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        llm = OpenAICompatibleLLM(
            [entry("first"), entry("second")],
            max_concurrency=2,
            backoff_seconds=0,
            client=client,
        )
        try:
            await llm.complete(request())
        finally:
            await client.aclose()

    with pytest.raises(LLMUnavailableError):
        asyncio.run(scenario())


def test_semaphore_limits_concurrent_calls():
    active = 0
    max_active = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.02)
        active -= 1
        return success_response()

    async def scenario():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        llm = OpenAICompatibleLLM(
            [entry("first")],
            max_concurrency=2,
            backoff_seconds=0,
            client=client,
        )
        try:
            results = await asyncio.gather(*(llm.complete(request()) for _ in range(6)))
        finally:
            await client.aclose()
        return results

    results = asyncio.run(scenario())
    assert all(result == '{"ok": true}' for result in results)
    assert max_active == 2


def test_malformed_response_triggers_fallback():
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "first.example":
            return httpx.Response(200, json={"unexpected": "shape"})
        return success_response()

    async def scenario():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        llm = OpenAICompatibleLLM(
            [entry("first"), entry("second")],
            max_concurrency=2,
            backoff_seconds=0,
            client=client,
        )
        try:
            return await llm.complete(request())
        finally:
            await client.aclose()

    assert asyncio.run(scenario()) == '{"ok": true}'


def test_empty_completion_triggers_fallback():
    seen: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host)
        if request.url.host == "first.example":
            return httpx.Response(
                200,
                json={
                    "id": "chatcmpl-empty",
                    "object": "chat.completion",
                    "created": 0,
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": ""},
                            "finish_reason": "stop",
                        }
                    ],
                },
            )
        return success_response()

    async def scenario():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        llm = OpenAICompatibleLLM(
            [entry("first"), entry("second")],
            max_concurrency=2,
            backoff_seconds=0,
            client=client,
        )
        try:
            return await llm.complete(request())
        finally:
            await client.aclose()

    assert asyncio.run(scenario()) == '{"ok": true}'
    assert seen == ["first.example", "second.example"]
