from typing import Annotated

from pydantic import StringConstraints

from skillpath.domain.base import ApiModel
from skillpath.domain.enums import WorkflowStage
from skillpath.domain.models import CandidateDirection, SessionState


class GeneratedReply(ApiModel):
    reply: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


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
    "Before I shape your support, how do you prefer to learn? For example, do you "
    "learn best through hands-on projects, a clear weekly structure, reading and "
    "exploring resources independently, or guided lessons? Tell me what tends to "
    "keep you engaged."
)
FORMAT_FOLLOWUP_QUESTION = (
    "Could you describe a learning experience that worked well for you? Was it "
    "practical project work, regular steps to follow, independent reading, or "
    "guided instruction?"
)
FORMAT_CHOICE_QUESTION = (
    "Which would help you most: a path organized around milestones, a week-by-week "
    "schedule, a curated set of resources to explore independently, or a guided "
    "course?"
)


def next_format_question(previous_questions: list[str]) -> str:
    if FORMAT_QUESTION in previous_questions:
        return FORMAT_FOLLOWUP_QUESTION
    if FORMAT_FOLLOWUP_QUESTION in previous_questions:
        return FORMAT_CHOICE_QUESTION
    if FORMAT_CHOICE_QUESTION in previous_questions:
        return FORMAT_CHOICE_QUESTION
    return FORMAT_QUESTION


def questions_for(fields: list[str]) -> list[str]:
    questions: list[str] = []
    seen: set[str] = set()
    for field in fields:
        key = field.strip()
        if not key or key.lower() in seen:
            continue
        seen.add(key.lower())
        questions.append(
            FIELD_QUESTIONS.get(key, FIELD_QUESTIONS["additionalProfileData"])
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
        return (
            session.pending_questions[0]
            if session.pending_questions
            else FORMAT_QUESTION
        )
    if session.stage == WorkflowStage.COMPLETED:
        return _plan_reply(session)
    return GOAL_QUESTION


def candidate_directions(session: SessionState) -> list[CandidateDirection]:
    if not session.interest_report:
        return []
    return list(session.interest_report.candidate_directions)


def _failed_reply(session: SessionState) -> str:
    return "I could not complete the current step. Please try again."


def _clarification_reply(session: SessionState) -> str:
    questions = session.pending_questions or [FIELD_QUESTIONS["additionalProfileData"]]
    return " ".join(questions)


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
        return "I could not prepare a recommendation. Please try again."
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
            location = f" - {source.url}" if source.url else ""
            lines.append(f"- {source.title}{location} (not independently verified)")
    return "\n".join(lines)
