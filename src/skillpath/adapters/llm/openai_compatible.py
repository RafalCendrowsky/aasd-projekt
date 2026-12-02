import asyncio
from dataclasses import dataclass
from typing import Any

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableLambda
from langchain_openai import ChatOpenAI

from skillpath.domain.errors import LLMUnavailableError
from skillpath.ports.llm import LLMRequest


@dataclass(frozen=True)
class ProviderEntry:
    provider: str
    model: str
    base_url: str
    api_key: str


class OpenAICompatibleLLM:
    """LangChain OpenAI-compatible chat model with an ordered fallback chain."""

    def __init__(
        self,
        entries: list[ProviderEntry],
        *,
        timeout_seconds: float = 60.0,
        max_concurrency: int = 2,
        backoff_seconds: float = 0.5,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not entries:
            raise ValueError("At least one LLM provider entry is required")
        self.entries = entries
        self.timeout_seconds = timeout_seconds
        self.backoff_seconds = backoff_seconds
        self.semaphore = asyncio.Semaphore(max_concurrency)
        self._client = client or httpx.AsyncClient()
        self._owns_client = client is None

        models = [
            ChatOpenAI(
                model=entry.model,
                base_url=entry.base_url,
                api_key=entry.api_key,
                timeout=timeout_seconds,
                max_retries=0,
                extra_body={"max_tokens": 2000},
                http_async_client=self._client,
            )
            for entry in entries
        ]
        fallbacks = [_provider_call(model, backoff_seconds) for model in models[1:]]
        primary = _provider_call(models[0], 0.0)
        self._chain = primary.with_fallbacks(fallbacks) if fallbacks else primary

    async def ainvoke(
        self,
        messages: list[BaseMessage],
        *,
        temperature: float | None = None,
    ) -> AIMessage:
        kwargs = {} if temperature is None else {"temperature": temperature}
        async with self.semaphore:
            try:
                result = await self._chain.ainvoke(messages, **kwargs)
            except Exception as exc:  # noqa: BLE001 - provider fallback boundary
                raise LLMUnavailableError(
                    "All configured LLM providers failed: " + str(exc)
                ) from exc

        if not isinstance(result, AIMessage):
            raise LLMUnavailableError("Provider returned an unexpected response type")
        if not _message_text(result).strip():
            raise LLMUnavailableError("Provider returned an empty completion")
        return result

    async def complete(self, request: LLMRequest) -> str:
        """Compatibility shim for older callers and fallback tests."""

        messages = [
            SystemMessage(content=request.system_prompt),
            HumanMessage(
                content=request.user_prompt,
                additional_kwargs={"action": request.action},
            ),
        ]
        response = await self.ainvoke(messages, temperature=request.temperature)
        return _message_text(response)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _provider_call(model: ChatOpenAI, delay: float) -> RunnableLambda:
    async def invoke(
        messages: list[BaseMessage],
        config: Any = None,
        **kwargs: Any,
    ) -> AIMessage:
        if delay > 0:
            await asyncio.sleep(delay)
        runnable = model.bind(**kwargs) if kwargs else model
        result = await runnable.ainvoke(messages, config=config)
        if not isinstance(result, AIMessage):
            raise LLMUnavailableError("Provider returned an unexpected response type")
        if not _message_text(result).strip():
            raise LLMUnavailableError("Provider returned an empty completion")
        return result

    return RunnableLambda(invoke)


def _message_text(message: AIMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return ""
