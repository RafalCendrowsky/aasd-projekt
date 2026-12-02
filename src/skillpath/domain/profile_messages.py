from pydantic import Field

from .base import ApiModel
from .enums import ProfileWriteMode, ProfileWriteOutcome, SupportFormat
from .models import (
    CompetencyReport,
    InterestReport,
    ProfileUpdateFields,
    RecommendationResult,
    UserProfile,
)


class LoadProfileRequest(ApiModel):
    user_id: str


class ProfileSnapshot(ApiModel):
    user_id: str
    profile_version: int
    profile: UserProfile


class CreateProfileRequest(ApiModel):
    user_id: str | None = None
    initial: ProfileUpdateFields | None = None


class ProfileChanges(ApiModel):
    updates: ProfileUpdateFields | None = None
    selected_direction: str | None = None
    selected_direction_rationale: str | None = None
    clear_selected_direction: bool = False
    support_format: SupportFormat | None = None

    def is_empty(self) -> bool:
        return (
            (self.updates is None or self.updates.is_empty())
            and not self.selected_direction
            and not self.clear_selected_direction
            and self.support_format is None
        )


class ProfileDerivedState(ApiModel):
    interest_report: InterestReport | None = None
    competency_report: CompetencyReport | None = None
    recommendation: RecommendationResult | None = None


class ProfileWriteRequest(ApiModel):
    user_id: str
    expected_version: int = Field(ge=1)
    mode: ProfileWriteMode
    changes: ProfileChanges | None = None
    derived_state: ProfileDerivedState | None = None


class ProfileWriteResult(ApiModel):
    status: ProfileWriteOutcome
    user_id: str
    profile_version: int
    changed: bool = False
    profile: UserProfile | None = None
    reason: str | None = None
    actual_version: int | None = None
