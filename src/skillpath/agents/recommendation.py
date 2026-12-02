from skillpath.domain.enums import Status
from skillpath.domain.models import RecommendationContext, RecommendationResult

from .analysis import AnalysisAgent
from .common import dedupe, ensure_missing_fields


class RecommendationAgent(AnalysisAgent[RecommendationContext, RecommendationResult]):
    name = "recommendation"
    prompt_name = "recommendation.txt"
    schema = RecommendationResult

    async def generate(self, context: RecommendationContext) -> RecommendationResult:
        return await self.assess(context)

    def postprocess(
        self, result: RecommendationResult, context: RecommendationContext
    ) -> RecommendationResult:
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
