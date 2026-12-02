from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class LLMRequest:
    action: str
    system_prompt: str
    user_prompt: str
    temperature: float = 0.2
    max_tokens: int = 2000


class LLMPort(Protocol):
    async def complete(self, request: LLMRequest) -> str: ...

    async def aclose(self) -> None: ...
