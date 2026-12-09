"""Typed backend configuration loaded from environment and local .env files."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    database_url: str = "sqlite+aiosqlite:///../data/devia.db"
    langgraph_checkpoint_db: Path = Path("../data/devia_checkpoints.db")
    langgraph_strict_msgpack: bool = True
    llm_routing_mode: Literal["round_robin_failover"] = "round_robin_failover"
    llm_max_dispatches_per_operation: int = Field(default=6, gt=0, le=100)
    llm_max_dispatches_per_session: int = Field(default=25, gt=0, le=1000)
    llm_operation_timeout_seconds: float = Field(default=120, gt=0, le=3600)
    llm_exact_cache_enabled: bool = True
    llm_providers_json: str = "[]"
    openai_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="OPENAI_API_KEY"
    )
    gemini_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="GEMINI_API_KEY"
    )
    groq_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="GROQ_API_KEY"
    )
    openrouter_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="OPENROUTER_API_KEY"
    )
    tavily_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="TAVILY_API_KEY"
    )
    search_provider: Literal["tavily"] = "tavily"
    research_max_searches_per_run: int = Field(default=5, gt=0, le=20)
    research_max_pages_per_run: int = Field(default=10, gt=0, le=20)
    research_timeout_seconds: float = Field(default=20, gt=0, le=120)

    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
