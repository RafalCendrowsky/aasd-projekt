from dataclasses import dataclass
from typing import Protocol

from langchain_core.messages import AIMessage, BaseMessage


@dataclass(frozen=True)
class LLMRequest:
    """Compatibility request used by the legacy adapter shims and fake call log."""

    action: str
    system_prompt: str
    user_prompt: str
    temperature: float = 0.2
    max_tokens: int = 2000


class LLMPort(Protocol):
    async def ainvoke(
        self,
        messages: list[BaseMessage],
        *,
        temperature: float | None = None,
    ) -> AIMessage: ...

    async def aclose(self) -> None: ...
