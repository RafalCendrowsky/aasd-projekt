import uuid

from skillpath.domain.base import utc_now
from skillpath.domain.enums import (
    DirectionStatus,
    ProfileWriteMode,
    ProfileWriteOutcome,
)
from skillpath.domain.errors import NotFoundError, VersionConflictError
from skillpath.domain.models import (
    ProfileReports,
    ProfileUpdateFields,
    SelectedDirection,
    Skill,
    SkillAssessment,
    UserProfile,
)
from skillpath.domain.profile_messages import (
    CreateProfileRequest,
    LoadProfileRequest,
    ProfileChanges,
    ProfileDerivedState,
    ProfileSnapshot,
    ProfileWriteRequest,
    ProfileWriteResult,
)
from skillpath.ports.repository import ProfileRepository


class ProfileManager:
    """Owns profile loading, validation, versioning and persistence."""

    def __init__(self, profiles: ProfileRepository) -> None:
        self.profiles = profiles

    async def create_profile(self, request: CreateProfileRequest) -> ProfileSnapshot:
        user_id = request.user_id or f"user-{uuid.uuid4().hex[:12]}"
        now = utc_now()
        profile = UserProfile(
            user_id=user_id,
            created_at=now,
            updated_at=now,
        )
        if request.initial is not None:
            self._merge_profile_updates(profile, request.initial)
        created = self.profiles.create_profile(profile)
        return self._snapshot(created)

    async def load_profile(self, request: LoadProfileRequest) -> ProfileSnapshot:
        profile = self.profiles.get_profile(request.user_id)
        if profile is None:
            raise NotFoundError(f"Profile {request.user_id} not found")
        return self._snapshot(profile)

    async def write_profile(self, request: ProfileWriteRequest) -> ProfileWriteResult:
        profile = self.profiles.get_profile(request.user_id)
        if profile is None:
            return ProfileWriteResult(
                status=ProfileWriteOutcome.REJECTED,
                user_id=request.user_id,
                profile_version=0,
                reason=f"Profile {request.user_id} not found",
            )
        if profile.profile_version != request.expected_version:
            return self._rejected(
                request,
                actual_version=profile.profile_version,
                reason=(
                    f"Profile version conflict for {request.user_id}: expected "
                    f"{request.expected_version}, actual {profile.profile_version}"
                ),
            )

        if request.mode == ProfileWriteMode.USER_DATA:
            changed = self._apply_changes(profile, request.changes)
            if not changed:
                return ProfileWriteResult(
                    status=ProfileWriteOutcome.COMMITTED,
                    user_id=profile.user_id,
                    profile_version=profile.profile_version,
                    changed=False,
                    profile=profile.model_copy(deep=True),
                )
            profile.reports = ProfileReports()
            profile.potential_gaps = []
            bump = True
        else:
            self._apply_derived_state(profile, request.derived_state)
            changed = True
            bump = False

        try:
            updated = self.profiles.save_profile(
                profile, request.expected_version, bump=bump
            )
        except VersionConflictError as exc:
            return self._rejected(
                request,
                actual_version=exc.actual,
                reason=str(exc),
            )
        except NotFoundError as exc:
            return self._rejected(request, reason=str(exc))

        return ProfileWriteResult(
            status=ProfileWriteOutcome.COMMITTED,
            user_id=updated.user_id,
            profile_version=updated.profile_version,
            changed=changed,
            profile=updated.model_copy(deep=True),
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

    @staticmethod
    def _snapshot(profile: UserProfile) -> ProfileSnapshot:
        return ProfileSnapshot(
            user_id=profile.user_id,
            profile_version=profile.profile_version,
            profile=profile.model_copy(deep=True),
        )

    @staticmethod
    def _rejected(
        request: ProfileWriteRequest,
        *,
        reason: str,
        actual_version: int | None = None,
    ) -> ProfileWriteResult:
        return ProfileWriteResult(
            status=ProfileWriteOutcome.REJECTED,
            user_id=request.user_id,
            profile_version=actual_version or 0,
            reason=reason,
            actual_version=actual_version,
        )
