from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_LLM_CHAIN = (
    "groq:llama-3.3-70b-versatile,"
    "groq:llama-3.1-8b-instant,"
    "openrouter:openrouter/free,"
    "openrouter:google/gemma-2-9b-it:free"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    app_name: str = "SkillPath API"
    database_path: Path = Field(
        default=Path("skillpath.db"),
        validation_alias="SKILLPATH_DATABASE_PATH",
    )
    llm_provider: Literal["fake", "openai-compatible"] = Field(
        default="fake",
        validation_alias="SKILLPATH_LLM_PROVIDER",
    )
    llm_chain: str = Field(
        default=DEFAULT_LLM_CHAIN,
        validation_alias="SKILLPATH_LLM_CHAIN",
    )
    llm_max_concurrency: int = Field(
        default=2,
        ge=1,
        validation_alias="SKILLPATH_LLM_MAX_CONCURRENCY",
    )
    llm_timeout_seconds: float = Field(
        default=60.0,
        gt=0,
        validation_alias="SKILLPATH_LLM_TIMEOUT_SECONDS",
    )
    llm_backoff_seconds: float = Field(
        default=0.5,
        ge=0,
        validation_alias="SKILLPATH_LLM_BACKOFF_SECONDS",
    )
    groq_api_key: str | None = Field(default=None, validation_alias="GROQ_API_KEY")
    openrouter_api_key: str | None = Field(
        default=None,
        validation_alias="OPENROUTER_API_KEY",
    )
    groq_base_url: str = Field(
        default="https://api.groq.com/openai/v1",
        validation_alias="GROQ_BASE_URL",
    )
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1",
        validation_alias="OPENROUTER_BASE_URL",
    )
