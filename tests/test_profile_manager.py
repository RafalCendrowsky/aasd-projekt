import asyncio

import pytest

from skillpath.adapters.persistence.sqlite import SqliteStore
from skillpath.agents.profile_manager import ProfileManager
from skillpath.domain.enums import Status, SupportFormat
from skillpath.domain.errors import NotFoundError, VersionConflictError
from skillpath.domain.models import (
    CandidateDirection,
    CompetencyReport,
    InterestReport,
    ProfileUpdateFields,
    Skill,
    SkillAssessment,
    SkillGap,
)
from skillpath.domain.profile_messages import ProfileChanges, ProfileDerivedState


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
        created = await manager.create(user_id="user-1", initial=initial_fields())
        loaded = await manager.load("user-1")
        return created, loaded

    created, loaded = asyncio.run(scenario())
    assert created.profile_version == 1
    assert created.user_id == "user-1"
    assert loaded.declared_skills[0].name == "Python"
    assert loaded.interests == ["artificial intelligence"]
    store.close()


def test_derived_write_sets_reports_without_version_bump():
    manager, store = build_manager()

    async def scenario():
        await manager.create(user_id="user-1", initial=initial_fields())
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
        updated = await manager.update_derived("user-1", 1, derived)
        loaded = await manager.load("user-1")
        return updated, loaded

    updated, loaded = asyncio.run(scenario())
    assert updated.profile_version == 1
    assert loaded.reports.interest is not None
    assert loaded.potential_gaps[0].skill == "Kotlin coroutines"
    assert loaded.transferable_skills[0].name == "Python"
    store.close()


def test_user_data_write_bumps_version_and_clears_derived_state():
    manager, store = build_manager()

    async def scenario():
        await manager.create(user_id="user-1", initial=initial_fields())
        await manager.update_derived(
            "user-1",
            1,
            ProfileDerivedState(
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
        updated = await manager.update_user_data(
            "user-1",
            1,
            ProfileChanges(
                updates=ProfileUpdateFields(
                    declared_skills=[Skill(name="Kotlin", level="basic")],
                    interests=["concurrent systems"],
                )
            ),
        )
        loaded = await manager.load("user-1")
        return updated, loaded

    updated, loaded = asyncio.run(scenario())
    assert updated.profile_version == 2
    assert loaded.profile_version == 2
    assert loaded.reports.interest is None
    assert loaded.potential_gaps == []
    assert {skill.name for skill in loaded.declared_skills} == {
        "Python",
        "Kotlin",
    }
    assert loaded.interests == [
        "artificial intelligence",
        "concurrent systems",
    ]
    store.close()


def test_noop_user_data_write_does_not_bump_version():
    manager, store = build_manager()

    async def scenario():
        await manager.create(user_id="user-1", initial=initial_fields())
        return await manager.update_user_data(
            "user-1",
            1,
            ProfileChanges(
                updates=ProfileUpdateFields(interests=["artificial intelligence"])
            ),
        )

    updated = asyncio.run(scenario())
    assert updated.profile_version == 1
    store.close()


def test_stale_version_is_rejected_and_profile_is_unchanged():
    manager, store = build_manager()

    async def scenario():
        await manager.create(user_id="user-1", initial=initial_fields())
        with pytest.raises(VersionConflictError):
            await manager.update_user_data(
                "user-1",
                99,
                ProfileChanges(updates=ProfileUpdateFields(interests=["other"])),
            )
        return await manager.load("user-1")

    loaded = asyncio.run(scenario())
    assert loaded.profile_version == 1
    assert loaded.interests == ["artificial intelligence"]
    store.close()


def test_unknown_profile_is_not_found():
    manager, store = build_manager()

    async def scenario():
        with pytest.raises(NotFoundError):
            await manager.update_user_data(
                "missing",
                1,
                ProfileChanges(updates=ProfileUpdateFields(interests=["other"])),
            )
        with pytest.raises(NotFoundError):
            await manager.load("missing")

    asyncio.run(scenario())
    store.close()


def test_direction_and_support_format_are_persisted_and_can_be_cleared():
    manager, store = build_manager()

    async def scenario():
        await manager.create(user_id="user-1", initial=initial_fields())
        set_profile = await manager.update_user_data(
            "user-1",
            1,
            ProfileChanges(
                selected_direction="Backend engineering",
                selected_direction_rationale="Fits the profile.",
                support_format=SupportFormat.ROADMAP,
            ),
        )
        clear_profile = await manager.update_user_data(
            "user-1",
            2,
            ProfileChanges(clear_selected_direction=True),
        )
        loaded = await manager.load("user-1")
        return set_profile, clear_profile, loaded

    set_profile, clear_profile, loaded = asyncio.run(scenario())
    assert set_profile.profile_version == 2
    assert clear_profile.profile_version == 3
    assert loaded.selected_direction is None
    assert loaded.support_format == SupportFormat.ROADMAP
    store.close()
