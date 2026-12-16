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


def test_ai_reply_is_returned_and_persisted():
    llm = FakeLLM(responses={"reply": {"reply": "What would you like to explore?"}})
    orchestrator, store, _ = build_orchestrator(llm)
    asyncio.run(orchestrator.create_user(user_id="user-1"))
    session = asyncio.run(orchestrator.create_session("user-1"))

    result = asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="Hello"))
    )

    assert result.reply == "What would you like to explore?"
    assert (
        store.get_session(session.session_id).conversation[-1].content == result.reply
    )
    assert any(call.action == "reply" for call in llm.calls)
    store.close()


def test_ai_reply_receives_completed_workflow_state():
    llm = FakeLLM(responses={"reply": {"reply": "Here is your personal plan."}})
    orchestrator, store, _ = build_orchestrator(llm)
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))

    result = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(
                message="I'd like a roadmap for Backend engineering.",
                goal_known=True,
                target_direction="Backend engineering",
                support_format=SupportFormat.ROADMAP,
            ),
        )
    )
    assert result.stage == WorkflowStage.AWAITING_COMPETENCY_CHECK
    result = asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="skip"))
    )

    reply_call = next(call for call in llm.calls if call.action == "reply")
    context = json.loads(reply_call.user_prompt.split("CONTEXT:\n", 1)[1])
    assert result.stage == WorkflowStage.COMPLETED
    assert result.reply == "Here is your personal plan."
    assert context["stage"] == "COMPLETED"
    assert context["selectedDirection"] == "Backend engineering"
    assert context["recommendation"]["roadmap"]
    assert (
        store.get_session(session.session_id).conversation[-1].content == result.reply
    )
    store.close()


def test_invalid_reply_is_repaired():
    llm = FakeLLM(
        responses={"reply": {"reply": "  "}, "reply.repair": {"reply": "Try this."}}
    )
    orchestrator, store, _ = build_orchestrator(llm)
    asyncio.run(orchestrator.create_user(user_id="user-1"))
    session = asyncio.run(orchestrator.create_session("user-1"))

    result = asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="Hello"))
    )

    assert result.reply == "Try this."
    assert any(call.action == "reply.repair" for call in llm.calls)
    store.close()


def test_reply_generation_failure_uses_safe_fallback():
    llm = FakeLLM(fail_actions={"reply"})
    orchestrator, store, _ = build_orchestrator(llm)
    asyncio.run(orchestrator.create_user(user_id="user-1"))
    session = asyncio.run(orchestrator.create_session("user-1"))

    result = asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="Hello"))
    )

    assert result.reply
    assert "Fake failure" not in result.reply
    assert (
        store.get_session(session.session_id).conversation[-1].content == result.reply
    )
    store.close()


def test_intake_receives_previous_turns_and_pending_questions():
    llm = FakeLLM()
    orchestrator, store, _ = build_orchestrator(llm)
    asyncio.run(orchestrator.create_user(user_id="user-1"))
    session = asyncio.run(orchestrator.create_session("user-1"))
    first = asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="Hello"))
    )

    asyncio.run(
        orchestrator.handle_message(
            session.session_id, MessageCommand(message="I want to explore")
        )
    )

    calls = [call for call in llm.calls if call.action == "intake"]
    context = json.loads(calls[-1].user_prompt.split("CONTEXT:\n", 1)[1])
    assert context["pendingQuestions"] == first.pending_questions
    assert {"role": "assistant", "content": first.reply} in context["recentTurns"]
    store.close()


def test_failed_intake_does_not_advance_the_workflow():
    llm = FakeLLM(fail_actions={"intake"})
    orchestrator, store, _ = build_orchestrator(llm)
    asyncio.run(orchestrator.create_user(user_id="user-1"))
    session = asyncio.run(orchestrator.create_session("user-1"))

    result = asyncio.run(
        orchestrator.handle_message(
            session.session_id, MessageCommand(message="I want to explore")
        )
    )

    assert result.stage == WorkflowStage.FAILED
    assert "Fake failure" not in result.reply
    assert store.get_session(session.session_id).goal_known is None
    store.close()


def test_uncertain_intake_asks_for_clarification_without_advancing():
    llm = FakeLLM()
    orchestrator, store, _ = build_orchestrator(llm)
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))
    completed = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(
                message="I'd like a roadmap for Backend engineering.",
                goal_known=True,
                target_direction="Backend engineering",
                support_format=SupportFormat.ROADMAP,
            ),
        )
    )
    assert completed.stage == WorkflowStage.AWAITING_COMPETENCY_CHECK
    completed = asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="skip"))
    )
    assert completed.stage == WorkflowStage.COMPLETED
    llm.responses["intake"] = {"goalKnown": False, "confidence": 0.1}

    result = asyncio.run(
        orchestrator.handle_message(
            session.session_id, MessageCommand(message="Maybe explore?")
        )
    )

    assert result.stage == WorkflowStage.AWAITING_CLARIFICATION
    assert result.pending_questions
    assert (
        store.get_session(session.session_id).selected_direction
        == "Backend engineering"
    )
    assert not any(call.action == "interest" for call in llm.calls)
    store.close()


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
                "name": "Backend engineering",
                "explanation": "Fits skills.",
                "confidence": 0.8,
            }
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
    assert result.stage == WorkflowStage.AWAITING_COMPETENCY_CHECK
    result = asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="skip"))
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
        if base == "reply":
            return json.dumps({"reply": "Please choose a direction."})
        if base == "competency_check_question":
            return json.dumps({"question": "How have you used Python?"})
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.02)
        active -= 1
        return json.dumps(PAYLOADS[base])

    orchestrator, store, llm = build_orchestrator(FakeLLM(handler=handler))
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
    assert not any(call.action.startswith("competency_check_") for call in llm.calls)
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
    assert result.stage == WorkflowStage.AWAITING_COMPETENCY_CHECK
    result = asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="skip"))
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
    orchestrator, store, llm = build_orchestrator()
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))

    discovery = asyncio.run(
        orchestrator.handle_message(
            session.session_id,
            MessageCommand(message="explore", goal_known=False),
        )
    )
    assert discovery.stage == WorkflowStage.AWAITING_DIRECTION
    assert not any(call.action.startswith("competency_check_") for call in llm.calls)

    direction = asyncio.run(
        orchestrator.select_direction(session.session_id, "Backend engineering")
    )
    assert direction.stage == WorkflowStage.AWAITING_CLARIFICATION
    assert "Advanced Backend engineering practices" in direction.reply
    assert "what level" in direction.reply
    direction = asyncio.run(orchestrator.handle_message(
        session.session_id,
        MessageCommand(message="I have used Python at an advanced level."),
    ))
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

    initial = asyncio.run(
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
    assert initial.stage == WorkflowStage.AWAITING_COMPETENCY_CHECK
    asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="skip"))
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
    orchestrator, store, llm = build_orchestrator()
    asyncio.run(orchestrator.create_user(user_id="user-1", initial=profile_fields()))
    session = asyncio.run(orchestrator.create_session("user-1"))

    initial = asyncio.run(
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
    assert initial.stage == WorkflowStage.AWAITING_COMPETENCY_CHECK
    asyncio.run(
        orchestrator.handle_message(session.session_id, MessageCommand(message="skip"))
    )
    completed = orchestrator.get_session(session.session_id)
    assert completed.stage == WorkflowStage.COMPLETED
    assert completed.recommendation is not None
    question_count = sum(call.action == "competency_check_question" for call in llm.calls)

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
    assert sum(call.action == "competency_check_question" for call in llm.calls) == question_count
    store.close()
