import asyncio

import pytest

from skillpath.adapters.persistence.sqlite import SqliteStore
from skillpath.agents.profile_manager import ProfileManager
from skillpath.domain.enums import (
    ProfileWriteMode,
    ProfileWriteOutcome,
    Status,
    SupportFormat,
)
from skillpath.domain.errors import NotFoundError
from skillpath.domain.models import (
    CandidateDirection,
    CompetencyReport,
    InterestReport,
    ProfileUpdateFields,
    Skill,
    SkillAssessment,
    SkillGap,
)
from skillpath.domain.profile_messages import (
    CreateProfileRequest,
    LoadProfileRequest,
    ProfileChanges,
    ProfileDerivedState,
    ProfileWriteRequest,
)


def build_manager():
    store = SqliteStore(":memory:")
    return ProfileManager(store), store


def initial_fields(**overrides) -> ProfileUpdateFields:
    values = {
        "declared_skills": [Skill(name="Python", level="advanced")],
        "interests": ["artificial intelligence"],
        "motivations": ["learning"],
    }
    values.update(overrides)
    return ProfileUpdateFields(**values)


def test_create_and_load_profile():
    manager, store = build_manager()

    async def scenario():
        created = await manager.create_profile(
            CreateProfileRequest(user_id="user-1", initial=initial_fields())
        )
        loaded = await manager.load_profile(LoadProfileRequest(user_id="user-1"))
        return created, loaded

    created, loaded = asyncio.run(scenario())
    assert created.profile_version == 1
    assert created.profile.user_id == "user-1"
    assert loaded.profile.declared_skills[0].name == "Python"
    assert loaded.profile.interests == ["artificial intelligence"]
    store.close()


def test_derived_write_sets_reports_without_version_bump():
    manager, store = build_manager()

    async def scenario():
        await manager.create_profile(
            CreateProfileRequest(user_id="user-1", initial=initial_fields())
        )
        derived = ProfileDerivedState(
            interest_report=InterestReport(
                status=Status.COMPLETED,
                candidate_directions=[
                    CandidateDirection(name="Backend", explanation="Fits.")
                ],
            ),
            competency_report=CompetencyReport(
                status=Status.COMPLETED,
                transferable_skills=[SkillAssessment(name="Python", level="advanced")],
                potential_gaps=[SkillGap(skill="Kotlin coroutines")],
            ),
        )
        result = await manager.write_profile(
            ProfileWriteRequest(
                user_id="user-1",
                expected_version=1,
                mode=ProfileWriteMode.DERIVED,
                derived_state=derived,
            )
        )
        loaded = await manager.load_profile(LoadProfileRequest(user_id="user-1"))
        return result, loaded

    result, loaded = asyncio.run(scenario())
    assert result.status == ProfileWriteOutcome.COMMITTED
    assert result.changed is True
    assert result.profile_version == 1
    assert loaded.profile.reports.interest is not None
    assert loaded.profile.potential_gaps[0].skill == "Kotlin coroutines"
    assert loaded.profile.transferable_skills[0].name == "Python"
    store.close()


def test_user_data_write_bumps_version_and_clears_derived_state():
    manager, store = build_manager()

    async def scenario():
        await manager.create_profile(
            CreateProfileRequest(user_id="user-1", initial=initial_fields())
        )
        await manager.write_profile(
            ProfileWriteRequest(
                user_id="user-1",
                expected_version=1,
                mode=ProfileWriteMode.DERIVED,
                derived_state=ProfileDerivedState(
                    interest_report=InterestReport(
                        status=Status.COMPLETED,
                        candidate_directions=[
                            CandidateDirection(name="Backend", explanation="Fits.")
                        ],
                    ),
                    competency_report=CompetencyReport(
                        status=Status.COMPLETED,
                        potential_gaps=[SkillGap(skill="Kotlin coroutines")],
                    ),
                ),
            )
        )
        result = await manager.write_profile(
            ProfileWriteRequest(
                user_id="user-1",
                expected_version=1,
                mode=ProfileWriteMode.USER_DATA,
                changes=ProfileChanges(
                    updates=ProfileUpdateFields(
                        declared_skills=[Skill(name="Kotlin", level="basic")],
                        interests=["concurrent systems"],
                    )
                ),
            )
        )
        loaded = await manager.load_profile(LoadProfileRequest(user_id="user-1"))
        return result, loaded

    result, loaded = asyncio.run(scenario())
    assert result.status == ProfileWriteOutcome.COMMITTED
    assert result.profile_version == 2
    assert loaded.profile.profile_version == 2
    assert loaded.profile.reports.interest is None
    assert loaded.profile.potential_gaps == []
    assert {skill.name for skill in loaded.profile.declared_skills} == {
        "Python",
        "Kotlin",
    }
    assert loaded.profile.interests == [
        "artificial intelligence",
        "concurrent systems",
    ]
    store.close()


def test_noop_user_data_write_does_not_bump_version():
    manager, store = build_manager()

    async def scenario():
        await manager.create_profile(
            CreateProfileRequest(user_id="user-1", initial=initial_fields())
        )
        return await manager.write_profile(
            ProfileWriteRequest(
                user_id="user-1",
                expected_version=1,
                mode=ProfileWriteMode.USER_DATA,
                changes=ProfileChanges(
                    updates=ProfileUpdateFields(interests=["artificial intelligence"])
                ),
            )
        )

    result = asyncio.run(scenario())
    assert result.status == ProfileWriteOutcome.COMMITTED
    assert result.changed is False
    assert result.profile_version == 1
    store.close()


def test_stale_version_is_rejected_and_profile_is_unchanged():
    manager, store = build_manager()

    async def scenario():
        await manager.create_profile(
            CreateProfileRequest(user_id="user-1", initial=initial_fields())
        )
        result = await manager.write_profile(
            ProfileWriteRequest(
                user_id="user-1",
                expected_version=99,
                mode=ProfileWriteMode.USER_DATA,
                changes=ProfileChanges(
                    updates=ProfileUpdateFields(interests=["other"])
                ),
            )
        )
        loaded = await manager.load_profile(LoadProfileRequest(user_id="user-1"))
        return result, loaded

    result, loaded = asyncio.run(scenario())
    assert result.status == ProfileWriteOutcome.REJECTED
    assert result.actual_version == 1
    assert loaded.profile.profile_version == 1
    assert loaded.profile.interests == ["artificial intelligence"]
    store.close()


def test_unknown_profile_is_rejected_or_not_found():
    manager, store = build_manager()

    async def scenario():
        result = await manager.write_profile(
            ProfileWriteRequest(
                user_id="missing",
                expected_version=1,
                mode=ProfileWriteMode.USER_DATA,
                changes=ProfileChanges(
                    updates=ProfileUpdateFields(interests=["other"])
                ),
            )
        )
        with pytest.raises(NotFoundError):
            await manager.load_profile(LoadProfileRequest(user_id="missing"))
        return result

    result = asyncio.run(scenario())
    assert result.status == ProfileWriteOutcome.REJECTED
    assert result.actual_version is None
    store.close()


def test_direction_and_support_format_are_persisted_and_can_be_cleared():
    manager, store = build_manager()

    async def scenario():
        await manager.create_profile(
            CreateProfileRequest(user_id="user-1", initial=initial_fields())
        )
        set_result = await manager.write_profile(
            ProfileWriteRequest(
                user_id="user-1",
                expected_version=1,
                mode=ProfileWriteMode.USER_DATA,
                changes=ProfileChanges(
                    selected_direction="Backend engineering",
                    selected_direction_rationale="Fits the profile.",
                    support_format=SupportFormat.ROADMAP,
                ),
            )
        )
        clear_result = await manager.write_profile(
            ProfileWriteRequest(
                user_id="user-1",
                expected_version=2,
                mode=ProfileWriteMode.USER_DATA,
                changes=ProfileChanges(clear_selected_direction=True),
            )
        )
        loaded = await manager.load_profile(LoadProfileRequest(user_id="user-1"))
        return set_result, clear_result, loaded

    set_result, clear_result, loaded = asyncio.run(scenario())
    assert set_result.profile_version == 2
    assert clear_result.profile_version == 3
    assert loaded.profile.selected_direction is None
    assert loaded.profile.support_format == SupportFormat.ROADMAP
    store.close()
