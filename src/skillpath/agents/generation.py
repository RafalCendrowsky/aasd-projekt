import json
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from skillpath.domain.errors import LLMResponseError
from skillpath.ports.llm import LLMPort, LLMRequest

ModelT = TypeVar("ModelT", bound=BaseModel)


def parse_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Response does not contain a JSON object")
    payload = json.loads(cleaned[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("Response JSON is not an object")
    return payload


async def generate_model(
    llm: LLMPort,
    *,
    action: str,
    system_prompt: str,
    context: dict[str, Any],
    schema: type[ModelT],
    temperature: float = 0.2,
) -> ModelT:
    context_text = json.dumps(context, ensure_ascii=False, indent=2, default=str)
    user_prompt = f"CONTEXT:\n{context_text}"
    raw = await llm.complete(
        LLMRequest(
            action=action,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
        )
    )
    try:
        return schema.model_validate(parse_json_object(raw))
    except (ValueError, ValidationError) as first_error:
        repair_prompt = (
            "Your previous response could not be validated against the required "
            "schema. Return a corrected JSON object only.\n\n"
            f"VALIDATION ERROR:\n{first_error}\n\n"
            f"PREVIOUS RESPONSE:\n{raw}\n\n"
            f"CONTEXT:\n{context_text}"
        )
        repaired = await llm.complete(
            LLMRequest(
                action=f"{action}.repair",
                system_prompt=system_prompt,
                user_prompt=repair_prompt,
                temperature=0.0,
            )
        )
        try:
            return schema.model_validate(parse_json_object(repaired))
        except (ValueError, ValidationError) as second_error:
            raise LLMResponseError(
                f"Invalid model output for {action}: {second_error}"
            ) from second_error
