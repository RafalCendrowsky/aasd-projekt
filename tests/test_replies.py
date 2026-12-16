from skillpath.agents.replies import (
    FORMAT_FOLLOWUP_QUESTION,
    build_reply,
    questions_for,
)
from skillpath.domain.enums import WorkflowStage
from skillpath.domain.models import (
    CandidateDirection,
    InterestReport,
    SessionState,
)


def test_format_fallback_uses_pending_followup():
    session = SessionState(
        session_id="s",
        user_id="u",
        stage=WorkflowStage.AWAITING_FORMAT,
        pending_questions=[FORMAT_FOLLOWUP_QUESTION],
    )
    assert build_reply(session) == FORMAT_FOLLOWUP_QUESTION


def test_clarification_fallback_never_exposes_unknown_field_names():
    questions = questions_for(["internalFieldName"])
    session = SessionState(
        session_id="s",
        user_id="u",
        stage=WorkflowStage.AWAITING_CLARIFICATION,
        pending_questions=questions,
    )
    assert "internalFieldName" not in build_reply(session)
    assert "information" in build_reply(session)


def test_direction_fallback_presents_human_readable_choices():
    session = SessionState(
        session_id="s",
        user_id="u",
        stage=WorkflowStage.AWAITING_DIRECTION,
        interest_report=InterestReport(
            candidate_directions=[
                CandidateDirection(
                    name="Backend engineering", explanation="You like APIs"
                )
            ]
        ),
    )
    reply = build_reply(session)
    assert "Backend engineering" in reply
    assert "You like APIs" in reply
    assert "Which one" in reply


def test_failure_fallback_does_not_expose_internal_errors():
    session = SessionState(
        session_id="s",
        user_id="u",
        stage=WorkflowStage.FAILED,
        last_error="provider-secret",
    )
    assert "provider-secret" not in build_reply(session)
    assert "try again" in build_reply(session).lower()
