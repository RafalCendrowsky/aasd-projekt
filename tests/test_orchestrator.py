import asyncio
import json

import pytest

from skillpath.adapters.llm.fake import FakeLLM
from skillpath.adapters.persistence.sqlite import SqliteStore
from skillpath.agents.competency import CompetencyAgent
from skillpath.agents.interest import InterestAgent
from skillpath.agents.orchestrator import OrchestratorAgent
from skillpath.agents.profile_manager import ProfileManager
from skillpath.agents.recommendation import RecommendationAgent
from skillpath.domain.commands import MessageCommand
from skillpath.domain.enums import Status, SupportFormat, WorkflowStage
from skillpath.domain.errors import VersionConflictError
from skillpath.domain.models import (
    ProfileUpdateFields,
    Skill,
    UserProfile,
    WorkExperience,
)
from skillpath.domain.profile_messages import ProfileChanges, ProfileDerivedState


def build_orchestrator(llm=None):
    llm = llm or FakeLLM()
    store = SqliteStore(":memory:")
    orchestrator = OrchestratorAgent(
        profile_manager=ProfileManager(store),
        sessions=store,
        reports=store,
        interest_agent=InterestAgent(llm),
        competency_agent=CompetencyAgent(llm),
        recommendation_agent=RecommendationAgent(llm),
        llm=llm,
    )
    return orchestrator, store, llm


class RecordingProfileManager:
    def __init__(self, inner: ProfileManager) -> None:
        self.inner = inner
        self.calls: list[str] = []

    async def create(
        self,
        *,
        user_id: str | None = None,
        initial: ProfileUpdateFields | None = None,
    ) -> UserProfile:
        self.calls.append("create")
        return await self.inner.create(user_id=user_id, initial=initial)

    async def load(self, user_id: str) -> UserProfile:
        self.calls.append("load")
        return await self.inner.load(user_id)

    async def update_user_data(
        self,
        user_id: str,
        expected_version: int,
        changes: ProfileChanges,
    ) -> UserProfile:
        self.calls.append("update_user_data")
        return await self.inner.update_user_data(user_id, expected_version, changes)

    async def update_derived(
        self,
        user_id: str,
        expected_version: int,
        derived: ProfileDerivedState,
    ) -> UserProfile:
        self.calls.append("update_derived")
        return await self.inner.update_derived(user_id, expected_version, derived)


def build_orchestrator_with_manager(profile_manager, store):
    llm = FakeLLM()
    orchestrator = OrchestratorAgent(
        profile_manager=profile_manager,
        sessions=store,
        reports=store,
        interest_agent=InterestAgent(llm),
        competency_agent=CompetencyAgent(llm),
        recommendation_agent=RecommendationAgent(llm),
        llm=llm,
    )
    return orchestrator, store


def profile_fields(**overrides) -> ProfileUpdateFields:
    values = {
        "declared_skills": [Skill(name="Python", level="advanced")],
        "work_experience": WorkExperience(
            industry="IT",
            roles=["Developer"],
            description="Builds backend services.",
        ),
        "interests": ["artificial intelligence"],
        "motivations": ["learning"],
    }
    values.update(overrides)
    return ProfileUpdateFields(**values)


PAYLOADS = {
    "interest": {
        "status": "COMPLETED",
        "candidateDirections": [
            {
                "name": f"Direction {index}",
                "explanation": "Fits skills.",
                "confidence": 0.8,
            }
            for index in range(6)
        ],
        "explanations": [],
        "missingFields": [],
    },
    "competency": {
        "status": "COMPLETED",
        "declaredSkills": [],
        "transferableSkills": [],
        "potentialGaps": [],
        "evidenceLevel": "SELF_DECLARED",
        "missingFields": [],
    },
    "recommendation": {
        "status": "COMPLETED",
        "roadmap": [{"order": 1, "title": "Step one", "description": "Do the work."}],
        "rationale": "Fits.",
        "missingFields": [],
        "sources": [],
    },
}


def test_orchestrator_uses_profile_manager_requests():
    store = SqliteStore(":memory:")
    recorder = RecordingProfileManager(ProfileManager(store))
    orchestrator, session_store = build_orchestrator_with_manager(recorder, store)

    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))
    result = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(
                message="go",
                goal_known=True,
                target_direction="Backend engineering",
                support_format=SupportFormat.ROADMAP,
            ),
        )
    )

    assert result.stage == WorkflowStage.COMPLETED
    assert "create" in recorder.calls
    assert "load" in recorder.calls
    assert "update_user_data" in recorder.calls
    assert "update_derived" in recorder.calls
    session_store.close()


def test_discovery_runs_interest_and_competency_concurrently():
    active = 0
    max_active = 0

    async def handler(request):
        nonlocal active, max_active
        base = request.action.split(".")[0]
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.02)
        active -= 1
        return json.dumps(PAYLOADS[base])

    orchestrator, store, _ = build_orchestrator(FakeLLM(handler=handler))
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))

    result = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(message="I want to explore", goal_known=False),
        )
    )
    assert result.stage == WorkflowStage.AWAITING_DIRECTION
    assert max_active == 2
    assert result.interest_report is not None
    assert result.competency_report is not None
    store.close()


def test_known_target_skips_interest_analysis_and_completes():
    orchestrator, store, llm = build_orchestrator()
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))

    result = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(
                message="I already know my direction",
                goal_known=True,
                target_direction="Backend engineering",
                support_format=SupportFormat.ROADMAP,
            ),
        )
    )
    assert result.stage == WorkflowStage.COMPLETED
    assert result.recommendation is not None
    actions = [call.action for call in llm.calls]
    assert "interest" not in actions
    assert "competency" in actions
    assert "recommendation" in actions
    store.close()


def test_incomplete_analysis_resumes_after_profile_update():
    orchestrator, store, _ = build_orchestrator()
    asyncio.run(
        orchestrator.create_user(user_id="user-1", initial=ProfileUpdateFields())
    )
    session = asyncio.run(orchestrator.create_session("user-1"))

    first = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(message="help me explore", goal_known=False),
        )
    )
    assert first.stage == WorkflowStage.AWAITING_CLARIFICATION
    assert first.status == Status.INCOMPLETE
    assert first.pending_questions

    profile = asyncio.run(orchestrator.get_profile("user-1"))
    updated = asyncio.run(
        orchestrator.update_profile(
            "user-1",
            profile_fields(),
            expected_version=profile.profile_version,
        )
    )
    assert updated.profile_version == profile.profile_version + 1

    second = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(message="here is my experience", goal_known=False),
        )
    )
    assert second.stage == WorkflowStage.AWAITING_DIRECTION
    assert second.status == Status.COMPLETED
    store.close()


def test_direction_selection_requires_format_then_creates_plan():
    orchestrator, store, _ = build_orchestrator()
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))

    discovery = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(message="explore", goal_known=False),
        )
    )
    assert discovery.stage == WorkflowStage.AWAITING_DIRECTION

    direction = asyncio.run(
        orchestrator.select_direction(session.session_id, "Backend engineering")
    )
    assert direction.stage == WorkflowStage.AWAITING_FORMAT

    completed = asyncio.run(
        orchestrator.set_support_format(session.session_id, SupportFormat.STUDY_PLAN)
    )
    assert completed.stage == WorkflowStage.COMPLETED
    assert completed.recommendation is not None
    profile = asyncio.run(orchestrator.get_profile("user-1"))
    assert profile.selected_direction is not None
    assert profile.selected_direction.name == "Backend engineering"
    assert profile.reports.recommendation is not None
    assert completed.recommendation.profile_version == profile.profile_version
    store.close()


def test_explicit_exploration_resets_confirmed_direction():
    orchestrator, store, _ = build_orchestrator()
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))

    asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(
                message="go",
                goal_known=True,
                target_direction="Backend engineering",
                support_format=SupportFormat.ROADMAP,
            ),
        )
    )
    reset = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(message="Help me explore instead", goal_known=False),
        )
    )
    assert reset.stage == WorkflowStage.AWAITING_DIRECTION
    profile = asyncio.run(orchestrator.get_profile("user-1"))
    assert profile.selected_direction is None
    store.close()


def test_profile_update_rejects_stale_version():
    orchestrator, store, _ = build_orchestrator()
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))

    with pytest.raises(VersionConflictError):
        asyncio.run(
            orchestrator.update_profile(
                "user-1",
                ProfileUpdateFields(interests=["other"]),
                expected_version=99,
            )
        )
    store.close()


def test_external_profile_update_invalidates_and_rebuilds_recommendation():
    orchestrator, store, _ = build_orchestrator()
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))

    asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(
                message="go",
                goal_known=True,
                target_direction="Backend engineering",
                support_format=SupportFormat.ROADMAP,
            ),
        )
    )
    completed = orchestrator.get_session(session.session_id)
    assert completed.stage == WorkflowStage.COMPLETED
    assert completed.recommendation is not None

    profile = asyncio.run(orchestrator.get_profile("user-1"))
    updated = asyncio.run(
        orchestrator.update_profile(
            "user-1",
            ProfileUpdateFields(declared_skills=[Skill(name="Kotlin", level="basic")]),
            expected_version=profile.profile_version,
        )
    )
    assert updated.profile_version > profile.profile_version

    refreshed = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(message="refresh", goal_known=True),
        )
    )
    assert refreshed.stage == WorkflowStage.COMPLETED
    assert refreshed.recommendation is not None
    assert refreshed.recommendation.profile_version == updated.profile_version
    store.close()
