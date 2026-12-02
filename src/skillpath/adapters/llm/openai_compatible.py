import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from skillpath.domain.errors import LLMUnavailableError
from skillpath.ports.llm import LLMRequest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProviderEntry:
    provider: str
    model: str
    base_url: str
    api_key: str


class OpenAICompatibleLLM:
    """Ordered OpenAI-compatible chat completion fallback chain."""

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

    async def complete(self, request: LLMRequest) -> str:
        errors: list[str] = []
        for index, entry in enumerate(self.entries):
            try:
                async with self.semaphore:
                    return await self._call(entry, request)
            except Exception as exc:  # noqa: BLE001 - fallback on any provider error
                errors.append(f"{entry.provider}/{entry.model}: {exc}")
                logger.warning(
                    "LLM attempt %s/%s failed for %s: %s",
                    index + 1,
                    len(self.entries),
                    entry.model,
                    exc,
                )
                if index + 1 < len(self.entries) and self.backoff_seconds > 0:
                    await asyncio.sleep(self.backoff_seconds)
        raise LLMUnavailableError(
            "All configured LLM providers failed: " + "; ".join(errors)
        )

    async def _call(self, entry: ProviderEntry, request: LLMRequest) -> str:
        url = entry.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": entry.model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {entry.api_key}",
            "Content-Type": "application/json",
        }
        response = await self._client.post(
            url,
            json=payload,
            headers=headers,
            timeout=self.timeout_seconds,
        )
        if response.status_code >= 400:
            raise LLMUnavailableError(
                f"HTTP {response.status_code}: {response.text[:300]}"
            )
        data = response.json()
        content = _extract_content(data)
        if not content or not content.strip():
            raise LLMUnavailableError("Provider returned an empty completion")
        return content

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _extract_content(data: dict[str, Any]) -> str:
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMUnavailableError("Malformed provider response") from exc
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return ""
