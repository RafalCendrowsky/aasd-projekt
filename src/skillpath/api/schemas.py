from pydantic import ConfigDict, StrictBool

from skillpath.domain.base import ApiModel


class CreateUserRequest(ApiModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str | None = None


class MessageRequest(ApiModel):
    model_config = ConfigDict(extra="forbid")

    message: str = ""


class CreateSessionRequest(ApiModel):
    model_config = ConfigDict(extra="forbid")

    goal_known: StrictBool | None = None


class HealthResponse(ApiModel):
    status: str
    llm_provider: str
    app_name: str
