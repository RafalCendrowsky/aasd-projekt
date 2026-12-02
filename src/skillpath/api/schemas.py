from pydantic import Field

from skillpath.domain.base import ApiModel
from skillpath.domain.enums import SupportFormat
from skillpath.domain.models import ProfileUpdateFields


class CreateUserRequest(ProfileUpdateFields):
    user_id: str | None = None


class UpdateProfileRequest(ProfileUpdateFields):
    expected_version: int = Field(ge=1)


class MessageRequest(ApiModel):
    message: str = ""
    goal_known: bool | None = None
    target_direction: str | None = None
    selected_direction: str | None = None
    support_format: SupportFormat | None = None
    profile_updates: ProfileUpdateFields | None = None


class DirectionRequest(ApiModel):
    direction: str = Field(min_length=1)
    expected_profile_version: int | None = Field(default=None, ge=1)


class SupportFormatRequest(ApiModel):
    support_format: SupportFormat
    expected_profile_version: int | None = Field(default=None, ge=1)


class HealthResponse(ApiModel):
    status: str
    llm_provider: str
    app_name: str
