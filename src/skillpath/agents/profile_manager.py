import uuid

from skillpath.domain.base import utc_now
from skillpath.domain.enums import DirectionStatus
from skillpath.domain.errors import NotFoundError, VersionConflictError
from skillpath.domain.models import (
    ProfileReports,
    ProfileUpdateFields,
    SelectedDirection,
    Skill,
    SkillAssessment,
    UserProfile,
)
from skillpath.domain.profile_messages import ProfileChanges, ProfileDerivedState
from skillpath.ports.repository import ProfileRepository


class ProfileManager:
    """Owns profile loading, validation, versioning and persistence."""

    def __init__(self, profiles: ProfileRepository) -> None:
        self.profiles = profiles

    async def create(
        self,
        *,
        user_id: str | None = None,
        initial: ProfileUpdateFields | None = None,
    ) -> UserProfile:
        resolved_id = user_id or f"user-{uuid.uuid4().hex[:12]}"
        now = utc_now()
        profile = UserProfile(
            user_id=resolved_id,
            created_at=now,
            updated_at=now,
        )
        if initial is not None:
            self._merge_profile_updates(profile, initial)
        return self.profiles.create_profile(profile).model_copy(deep=True)

    async def load(self, user_id: str) -> UserProfile:
        return self._get(user_id).model_copy(deep=True)

    async def update_user_data(
        self,
        user_id: str,
        expected_version: int,
        changes: ProfileChanges,
    ) -> UserProfile:
        profile = self._get(user_id)
        self._check_version(profile, expected_version)
        if not self._apply_changes(profile, changes):
            return profile.model_copy(deep=True)

        profile.reports = ProfileReports()
        profile.potential_gaps = []
        updated = self.profiles.save_profile(profile, expected_version, bump=True)
        return updated.model_copy(deep=True)

    async def update_derived(
        self,
        user_id: str,
        expected_version: int,
        derived: ProfileDerivedState,
    ) -> UserProfile:
        profile = self._get(user_id)
        self._check_version(profile, expected_version)
        self._apply_derived_state(profile, derived)
        updated = self.profiles.save_profile(profile, expected_version, bump=False)
        return updated.model_copy(deep=True)

    def _get(self, user_id: str) -> UserProfile:
        profile = self.profiles.get_profile(user_id)
        if profile is None:
            raise NotFoundError(f"Profile {user_id} not found")
        return profile

    @staticmethod
    def _check_version(profile: UserProfile, expected_version: int) -> None:
        if profile.profile_version != expected_version:
            raise VersionConflictError(
                profile.user_id,
                expected_version,
                profile.profile_version,
            )

    def _apply_changes(
        self, profile: UserProfile, changes: ProfileChanges | None
    ) -> bool:
        if changes is None or changes.is_empty():
            return False
        changed = False
        if changes.clear_selected_direction and profile.selected_direction is not None:
            profile.selected_direction = None
            changed = True
        if changes.selected_direction:
            name = changes.selected_direction.strip()
            current = profile.selected_direction
            if not (
                current is not None
                and current.name.lower() == name.lower()
                and current.status == DirectionStatus.CONFIRMED
            ):
                profile.selected_direction = SelectedDirection(
                    name=name,
                    status=DirectionStatus.CONFIRMED,
                    rationale=changes.selected_direction_rationale,
                    confirmed_at=utc_now(),
                )
                changed = True
        if (
            changes.support_format is not None
            and profile.support_format != changes.support_format
        ):
            profile.support_format = changes.support_format
            changed = True
        if changes.updates is not None and not changes.updates.is_empty():
            if self._merge_profile_updates(profile, changes.updates):
                changed = True
        return changed

    def _apply_derived_state(
        self, profile: UserProfile, derived: ProfileDerivedState | None
    ) -> None:
        derived = derived or ProfileDerivedState()
        profile.reports = ProfileReports(
            interest=derived.interest_report,
            competency=derived.competency_report,
            recommendation=derived.recommendation,
        )
        if derived.competency_report is not None:
            profile.potential_gaps = list(derived.competency_report.potential_gaps)
            if derived.competency_report.transferable_skills:
                profile.transferable_skills = [
                    self._skill_from_assessment(item)
                    for item in derived.competency_report.transferable_skills
                ]
        else:
            profile.potential_gaps = []

    def _merge_profile_updates(
        self, profile: UserProfile, updates: ProfileUpdateFields
    ) -> bool:
        changed = False
        if updates.career_summary is not None:
            if profile.career_summary != updates.career_summary:
                profile.career_summary = updates.career_summary
                changed = True
        if updates.work_experience is not None:
            if profile.work_experience != updates.work_experience:
                profile.work_experience = updates.work_experience
                changed = True
        if updates.declared_skills is not None:
            merged, skills_changed = self._merge_skills(
                profile.declared_skills, updates.declared_skills
            )
            if skills_changed:
                profile.declared_skills = merged
                changed = True
        if updates.transferable_skills is not None:
            merged, skills_changed = self._merge_skills(
                profile.transferable_skills, updates.transferable_skills
            )
            if skills_changed:
                profile.transferable_skills = merged
                changed = True
        for field_name in (
            "interests",
            "motivations",
            "preferred_tasks",
            "constraints",
            "target_competencies",
            "notes",
        ):
            values = getattr(updates, field_name)
            if values is not None:
                merged, list_changed = self._merge_strings(
                    getattr(profile, field_name), values
                )
                if list_changed:
                    setattr(profile, field_name, merged)
                    changed = True
        if updates.preferred_environment is not None:
            if profile.preferred_environment != updates.preferred_environment:
                profile.preferred_environment = updates.preferred_environment
                changed = True
        return changed

    @staticmethod
    def _merge_skills(
        existing: list[Skill], incoming: list[Skill]
    ) -> tuple[list[Skill], bool]:
        result = list(existing)
        index = {skill.name.strip().lower(): i for i, skill in enumerate(result)}
        changed = False
        for skill in incoming:
            key = skill.name.strip().lower()
            if not key:
                continue
            if key in index:
                if result[index[key]] != skill:
                    result[index[key]] = skill
                    changed = True
            else:
                index[key] = len(result)
                result.append(skill)
                changed = True
        return result, changed

    @staticmethod
    def _merge_strings(
        existing: list[str], incoming: list[str]
    ) -> tuple[list[str], bool]:
        result = list(existing)
        seen = {item.strip().lower() for item in result}
        changed = False
        for item in incoming:
            cleaned = item.strip()
            if not cleaned:
                continue
            key = cleaned.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(cleaned)
            changed = True
        return result, changed

    @staticmethod
    def _skill_from_assessment(item: SkillAssessment) -> Skill:
        return Skill(
            name=item.name,
            level=item.level,
            evidence=item.evidence,
        )
