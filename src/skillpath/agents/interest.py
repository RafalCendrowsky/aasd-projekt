from skillpath.domain.enums import Status
from skillpath.domain.models import InterestContext, InterestReport

from .analysis import AnalysisAgent
from .common import dedupe, ensure_missing_fields


class InterestAgent(AnalysisAgent[InterestContext, InterestReport]):
    name = "interest"
    prompt_name = "interest.txt"
    schema = InterestReport

    def postprocess(
        self, report: InterestReport, context: InterestContext
    ) -> InterestReport:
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
