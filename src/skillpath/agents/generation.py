import json
from typing import Any, TypeVar

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import BaseMessage
from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel

from skillpath.domain.errors import LLMError, LLMResponseError
from skillpath.ports.llm import LLMPort

ModelT = TypeVar("ModelT", bound=BaseModel)


class StructuredChain:
    """LangChain-backed structured generation with one repair attempt."""

    def __init__(self, llm: LLMPort) -> None:
        self.llm = llm
        self.prompt = ChatPromptTemplate.from_messages(
            [
                ("system", "{system_prompt}"),
                ("human", "CONTEXT:\n{context}"),
            ]
        )
        self.repair_prompt = ChatPromptTemplate.from_messages(
            [
                ("system", "{system_prompt}"),
                (
                    "human",
                    "Your previous response could not be validated against the "
                    "required schema. Return a corrected JSON object only.\n\n"
                    "VALIDATION ERROR:\n{error}\n\n"
                    "PREVIOUS RESPONSE:\n{previous}\n\n"
                    "CONTEXT:\n{context}",
                ),
            ]
        )

    async def invoke(
        self,
        *,
        action: str,
        system_prompt: str,
        context: dict[str, Any],
        schema: type[ModelT],
        temperature: float = 0.2,
    ) -> ModelT:
        context_text = json.dumps(context, ensure_ascii=False, indent=2, default=str)
        parser = PydanticOutputParser(pydantic_object=schema)
        messages = _tag(
            self.prompt.format_messages(
                system_prompt=system_prompt,
                context=context_text,
            ),
            action,
        )
        raw = None
        try:
            raw = await self.llm.ainvoke(messages, temperature=temperature)
            return parser.invoke(_message_text(raw))
        except LLMError:
            raise
        except (OutputParserException, ValueError) as first_error:
            previous = _message_text(raw) if raw is not None else ""
            repair_messages = _tag(
                self.repair_prompt.format_messages(
                    system_prompt=system_prompt,
                    error=str(first_error),
                    previous=previous,
                    context=context_text,
                ),
                f"{action}.repair",
            )
            try:
                repaired = await self.llm.ainvoke(repair_messages, temperature=0.0)
                return parser.invoke(_message_text(repaired))
            except LLMError:
                raise
            except (OutputParserException, ValueError) as second_error:
                raise LLMResponseError(
                    f"Invalid model output for {action}: {second_error}"
                ) from second_error


async def generate_model(
    llm: LLMPort,
    *,
    action: str,
    system_prompt: str,
    context: dict[str, Any],
    schema: type[ModelT],
    temperature: float = 0.2,
) -> ModelT:
    return await StructuredChain(llm).invoke(
        action=action,
        system_prompt=system_prompt,
        context=context,
        schema=schema,
        temperature=temperature,
    )


def _tag(messages: list[BaseMessage], action: str) -> list[BaseMessage]:
    return [
        message.model_copy(
            update={
                "additional_kwargs": {
                    **message.additional_kwargs,
                    "action": action,
                }
            }
        )
        for message in messages
    ]


def _message_text(message: BaseMessage) -> str:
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
