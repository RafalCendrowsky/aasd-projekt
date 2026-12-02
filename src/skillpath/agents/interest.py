from skillpath.domain.enums import Status
from skillpath.domain.errors import LLMError
from skillpath.domain.models import InterestContext, InterestReport
from skillpath.ports.llm import LLMPort

from .common import dedupe, ensure_missing_fields
from .generation import generate_model
from .prompts import load_prompt


class InterestAgent:
    name = "interest"

    def __init__(self, llm: LLMPort) -> None:
        self.llm = llm
        self.system_prompt = load_prompt("interest.txt")

    async def assess(self, context: InterestContext) -> InterestReport:
        try:
            report = await generate_model(
                self.llm,
                action="interest",
                system_prompt=self.system_prompt,
                context=context.model_dump(mode="json", by_alias=True),
                schema=InterestReport,
            )
        except LLMError as exc:
            return InterestReport(
                status=Status.FAILED,
                profile_version=context.profile_version,
                conversation_id=context.conversation_id,
                reason=str(exc),
            )

        report.profile_version = context.profile_version
        report.conversation_id = context.conversation_id
        if report.status == Status.COMPLETED and not report.candidate_directions:
            report.status = Status.INCOMPLETE
            report.missing_fields = dedupe(
                report.missing_fields + ["interests", "preferredTasks"]
            )
        report.missing_fields = ensure_missing_fields(
            report.status.value,
            report.missing_fields,
            "additionalProfileData",
        )
        if report.status == Status.FAILED and not report.reason:
            report.reason = "The interest analysis did not produce a valid result."
        return report
