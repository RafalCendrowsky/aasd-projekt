from skillpath.domain.enums import Status
from skillpath.domain.errors import LLMError
from skillpath.domain.models import CompetencyContext, CompetencyReport
from skillpath.ports.llm import LLMPort

from .common import ensure_missing_fields
from .generation import generate_model
from .prompts import load_prompt


class CompetencyAgent:
    name = "competency"

    def __init__(self, llm: LLMPort) -> None:
        self.llm = llm
        self.system_prompt = load_prompt("competency.txt")

    async def assess(self, context: CompetencyContext) -> CompetencyReport:
        try:
            report = await generate_model(
                self.llm,
                action="competency",
                system_prompt=self.system_prompt,
                context=context.model_dump(mode="json", by_alias=True),
                schema=CompetencyReport,
            )
        except LLMError as exc:
            return CompetencyReport(
                status=Status.FAILED,
                profile_version=context.profile_version,
                conversation_id=context.conversation_id,
                reason=str(exc),
            )

        report.profile_version = context.profile_version
        report.conversation_id = context.conversation_id
        if (
            report.status == Status.COMPLETED
            and context.include_gaps
            and not context.target_direction
            and not context.target_competencies
        ):
            report.status = Status.INCOMPLETE
            report.missing_fields = ensure_missing_fields(
                report.status.value,
                report.missing_fields + ["targetDirection"],
                "targetDirection",
            )
        report.missing_fields = ensure_missing_fields(
            report.status.value,
            report.missing_fields,
            "additionalProfileData",
        )
        if report.status == Status.FAILED and not report.reason:
            report.reason = "The competency analysis did not produce a valid result."
        return report
