"""Secret-safe provider settings API response schemas."""

from pydantic import BaseModel, ConfigDict


class ProviderModelStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_id: str
    protocol: str
    base_url: str
    account_group: str
    priority: int
    model_id: str
    enabled: bool
    configured_enabled: bool
    key_present: bool
    disabled_reason: str | None
    capabilities: list[str]
    eligible_tasks: list[str]
    max_context_tokens: int | None
    max_output_tokens: int | None
    quality_tier: str | None
