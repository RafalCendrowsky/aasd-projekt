from skillpath.domain.enums import Status
from skillpath.domain.models import CompetencyContext, CompetencyReport

from .analysis import AnalysisAgent
from .common import ensure_missing_fields


class CompetencyAgent(AnalysisAgent[CompetencyContext, CompetencyReport]):
    name = "competency"
    prompt_name = "competency.txt"
    schema = CompetencyReport

    def postprocess(
        self, report: CompetencyReport, context: CompetencyContext
    ) -> CompetencyReport:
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
