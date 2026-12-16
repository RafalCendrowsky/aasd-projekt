import asyncio

import pytest

from skillpath.adapters.llm.fake import FakeLLM
from skillpath.agents.competency import CompetencyAgent
from skillpath.agents.interest import InterestAgent
from skillpath.agents.recommendation import RecommendationAgent
from skillpath.domain.enums import Status, SupportFormat
from skillpath.domain.models import (
    CompetencyContext,
    InterestContext,
    RecommendationContext,
    Skill,
    WorkExperience,
)


def run(coro):
    return asyncio.run(coro)


def interest_context() -> InterestContext:
    return InterestContext(
        user_id="user-1",
        session_id="session-1",
        profile_version=3,
        conversation_id="conv-1",
        interests=["artificial intelligence"],
        motivations=["learning"],
        preferred_tasks=["building systems"],
    )


def competency_context(*, include_gaps: bool, target: str | None = None):
    return CompetencyContext(
        user_id="user-1",
        session_id="session-1",
        profile_version=3,
        conversation_id="conv-1",
        work_experience=WorkExperience(
            industry="IT", roles=["Developer"], description="Builds services."
        ),
        declared_skills=[Skill(name="Python", level="advanced")],
        target_direction=target,
        include_gaps=include_gaps,
    )


def test_interest_agent_returns_report_with_context_version():
    report = run(InterestAgent(FakeLLM()).assess(interest_context()))
    assert report.status == Status.COMPLETED
    assert report.profile_version == 3
    assert report.conversation_id == "conv-1"
    names = {item.name.strip().casefold() for item in report.candidate_directions}
    assert len(names) >= 6


@pytest.mark.parametrize(
    "names",
    [
        ["A", "B", "C", "D", "E"],
        ["A", "B", "C", "D", "E", " a "],
        ["A", "B", "C", "D", "E", " "],
    ],
)
def test_discovery_rejects_fewer_than_six_distinct_directions(names):
    llm = FakeLLM(
        responses={
            "interest": {
                "status": "COMPLETED",
                "candidateDirections": [
                    {"name": name, "explanation": "A possibility to explore."}
                    for name in names
                ],
            }
        }
    )
    report = run(InterestAgent(llm).assess(interest_context()))
    assert report.status == Status.FAILED
    assert "6 distinct" in report.reason


def test_discovery_removes_duplicate_and_empty_names():
    names = ["A", "B", "C", "D", "E", "F", " a ", " "]
    llm = FakeLLM(
        responses={
            "interest": {
                "status": "COMPLETED",
                "candidateDirections": [
                    {"name": name, "explanation": "A possibility to explore."}
                    for name in names
                ],
            }
        }
    )
    report = run(InterestAgent(llm).assess(interest_context()))
    assert report.status == Status.COMPLETED
    assert [item.name for item in report.candidate_directions] == names[:6]


def test_targeted_interest_analysis_does_not_require_six_directions():
    context = interest_context().model_copy(update={"target_direction": "Backend"})
    report = run(InterestAgent(FakeLLM()).assess(context))
    assert report.status == Status.COMPLETED
    assert len(report.candidate_directions) == 2


def test_invalid_json_is_repaired():
    llm = FakeLLM(
        responses={
            "interest": "this is not json",
            "interest.repair": {
                "status": "COMPLETED",
                "candidateDirections": [
                    {"name": f"Direction {index}", "explanation": "Fits."}
                    for index in range(6)
                ],
                "explanations": [],
                "missingFields": [],
            },
        }
    )
    report = run(InterestAgent(llm).assess(interest_context()))
    assert report.status == Status.COMPLETED
    assert [call.action for call in llm.calls] == ["interest", "interest.repair"]


def test_unrecoverable_invalid_json_returns_failed():
    llm = FakeLLM(responses={"interest": "not json", "interest.repair": "still bad"})
    report = run(InterestAgent(llm).assess(interest_context()))
    assert report.status == Status.FAILED
    assert "Invalid model output" in (report.reason or "")


def test_llm_failure_returns_failed_status():
    report = run(
        InterestAgent(FakeLLM(fail_actions={"interest"})).assess(interest_context())
    )
    assert report.status == Status.FAILED
    assert report.reason


def test_competency_gap_analysis_without_target_is_incomplete():
    report = run(
        CompetencyAgent(FakeLLM()).assess(
            competency_context(include_gaps=True, target=None)
        )
    )
    assert report.status == Status.INCOMPLETE
    assert "targetDirection" in report.missing_fields


def test_competency_discovery_without_target_is_complete():
    report = run(
        CompetencyAgent(FakeLLM()).assess(
            competency_context(include_gaps=False, target=None)
        )
    )
    assert report.status == Status.COMPLETED
    assert report.potential_gaps == []


def test_recommendation_agent_builds_roadmap():
    competency = run(
        CompetencyAgent(FakeLLM()).assess(
            competency_context(include_gaps=True, target="Backend engineering")
        )
    )
    context = RecommendationContext(
        user_id="user-1",
        session_id="session-1",
        profile_version=3,
        conversation_id="conv-1",
        selected_direction="Backend engineering",
        competency_report=competency,
        support_format=SupportFormat.ROADMAP,
        interests=["artificial intelligence"],
    )
    result = run(RecommendationAgent(FakeLLM()).generate(context))
    assert result.status == Status.COMPLETED
    assert result.profile_version == 3
    assert len(result.roadmap) >= 3
    assert result.roadmap[0].order == 1
