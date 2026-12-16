from skillpath.domain.enums import Status
from skillpath.domain.models import InterestContext, InterestReport

from .analysis import AnalysisAgent
from .common import dedupe, ensure_missing_fields

MIN_DISCOVERY_DIRECTIONS = 6


class InterestAgent(AnalysisAgent[InterestContext, InterestReport]):
    name = "interest"
    prompt_name = "interest.txt"
    schema = InterestReport

    def postprocess(
        self, report: InterestReport, context: InterestContext
    ) -> InterestReport:
        seen: set[str] = set()
        distinct = []
        for candidate in report.candidate_directions:
            name = " ".join(candidate.name.split())
            key = name.casefold()
            if key and key not in seen:
                distinct.append(candidate.model_copy(update={"name": name}))
                seen.add(key)
        report.candidate_directions = distinct

        if report.status == Status.COMPLETED and not report.candidate_directions:
            report.status = Status.INCOMPLETE
            report.missing_fields = dedupe(
                report.missing_fields + ["interests", "preferredTasks"]
            )
        elif (
            report.status == Status.COMPLETED
            and not context.target_direction
            and len(report.candidate_directions) < MIN_DISCOVERY_DIRECTIONS
        ):
            report.status = Status.FAILED
            report.reason = (
                "The interest analysis could not provide at least "
                f"{MIN_DISCOVERY_DIRECTIONS} distinct directions. Please retry."
            )
        report.missing_fields = ensure_missing_fields(
            report.status.value,
            report.missing_fields,
            "additionalProfileData",
        )
        if report.status == Status.FAILED and not report.reason:
            report.reason = "The interest analysis did not produce a valid result."
        return report
