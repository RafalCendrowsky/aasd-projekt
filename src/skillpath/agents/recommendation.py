from skillpath.domain.enums import Status
from skillpath.domain.errors import LLMError
from skillpath.domain.models import RecommendationContext, RecommendationResult
from skillpath.ports.llm import LLMPort

from .common import dedupe, ensure_missing_fields
from .generation import generate_model
from .prompts import load_prompt


class RecommendationAgent:
    name = "recommendation"

    def __init__(self, llm: LLMPort) -> None:
        self.llm = llm
        self.system_prompt = load_prompt("recommendation.txt")

    async def generate(self, context: RecommendationContext) -> RecommendationResult:
        try:
            result = await generate_model(
                self.llm,
                action="recommendation",
                system_prompt=self.system_prompt,
                context=context.model_dump(mode="json", by_alias=True),
                schema=RecommendationResult,
            )
        except LLMError as exc:
            return RecommendationResult(
                status=Status.FAILED,
                profile_version=context.profile_version,
                conversation_id=context.conversation_id,
                reason=str(exc),
            )

        result.profile_version = context.profile_version
        result.conversation_id = context.conversation_id
        if result.status == Status.COMPLETED and not result.roadmap:
            result.status = Status.INCOMPLETE
            result.missing_fields = dedupe(
                result.missing_fields + ["roadmap", "competencyReport"]
            )
        result.missing_fields = ensure_missing_fields(
            result.status.value,
            result.missing_fields,
            "additionalProfileData",
        )
        if result.status == Status.COMPLETED and not result.rationale:
            result.rationale = (
                "The plan follows the confirmed direction and addresses the "
                "identified gaps."
            )
        if result.status == Status.FAILED and not result.reason:
            result.reason = "The recommendation did not produce a valid result."
        return result
