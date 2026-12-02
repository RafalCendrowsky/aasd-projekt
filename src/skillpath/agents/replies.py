from skillpath.domain.enums import WorkflowStage
from skillpath.domain.models import CandidateDirection, SessionState

FIELD_QUESTIONS = {
    "declaredSkills": (
        "Which skills, tools or technologies have you used professionally, and at "
        "what level?"
    ),
    "workExperience": (
        "Please describe your professional experience: industry, roles and main "
        "responsibilities."
    ),
    "interests": "Which topics, activities or problems do you find most engaging?",
    "preferredTasks": "Which kinds of tasks would you like to do more of?",
    "motivations": "What motivates you in your career?",
    "targetDirection": "Which development direction would you like to pursue?",
    "targetCompetencies": (
        "Which competencies does the target direction require? If you are not sure, "
        "leave this to the competency analysis."
    ),
    "additionalProfileData": (
        "Please provide any additional profile information that would help the "
        "analysis."
    ),
    "roadmap": "The plan needs more profile or preference information.",
}

GOAL_QUESTION = (
    "Do you already know which development direction you want to pursue, or should I "
    "help you find possible directions?"
)
DIRECTION_QUESTION = "Which development direction would you like to pursue?"
FORMAT_QUESTION = (
    "Which form of support would you like? Choose one of: ROADMAP, STUDY_PLAN, "
    "MATERIAL_LIST, COURSE_RECOMMENDATION."
)


def questions_for(fields: list[str]) -> list[str]:
    questions: list[str] = []
    seen: set[str] = set()
    for field in fields:
        key = field.strip()
        if not key or key.lower() in seen:
            continue
        seen.add(key.lower())
        questions.append(
            FIELD_QUESTIONS.get(key, f"Please provide information about: {key}.")
        )
    if not questions:
        questions.append(FIELD_QUESTIONS["additionalProfileData"])
    return questions


def build_reply(session: SessionState) -> str:
    if session.stage == WorkflowStage.FAILED:
        return _failed_reply(session)
    if session.stage == WorkflowStage.AWAITING_CLARIFICATION:
        return _clarification_reply(session)
    if session.stage == WorkflowStage.AWAITING_DIRECTION:
        return _direction_reply(session)
    if session.stage == WorkflowStage.AWAITING_FORMAT:
        return FORMAT_QUESTION
    if session.stage == WorkflowStage.COMPLETED:
        return _plan_reply(session)
    return GOAL_QUESTION


def candidate_directions(session: SessionState) -> list[CandidateDirection]:
    if not session.interest_report:
        return []
    return list(session.interest_report.candidate_directions)


def _failed_reply(session: SessionState) -> str:
    reason = session.last_error or "an unexpected error occurred"
    return (
        "I could not complete the current step because: "
        f"{reason}. You can retry by sending another message."
    )


def _clarification_reply(session: SessionState) -> str:
    questions = session.pending_questions or [FIELD_QUESTIONS["additionalProfileData"]]
    return "I need a little more information:\n" + "\n".join(
        f"- {question}" for question in questions
    )


def _direction_reply(session: SessionState) -> str:
    candidates = candidate_directions(session)
    if not candidates:
        return DIRECTION_QUESTION
    lines = ["Based on your profile, these directions look plausible:"]
    for index, item in enumerate(candidates, start=1):
        lines.append(f"{index}. {item.name} - {item.explanation}")
    lines.append(
        "Which one would you like to pursue? You can confirm one of these "
        "or name a different direction."
    )
    return "\n".join(lines)


def _plan_reply(session: SessionState) -> str:
    result = session.recommendation
    if result is None:
        return "Your recommendation is ready."
    lines = [
        (
            "Your plan for "
            f"{session.selected_direction or 'the selected direction'} "
            "is ready:"
        ),
    ]
    for step in sorted(result.roadmap, key=lambda item: item.order):
        effort = f" ({step.estimated_effort})" if step.estimated_effort else ""
        lines.append(f"{step.order}. {step.title}{effort}")
        lines.append(f"   {step.description}")
    lines.append("")
    lines.append(f"Why this plan: {result.rationale}")
    if result.sources:
        lines.append("Suggested sources:")
        for source in result.sources:
            verified = "verified" if source.verified else "not verified"
            location = f" - {source.url}" if source.url else ""
            lines.append(f"- {source.title}{location} ({verified})")
    return "\n".join(lines)
