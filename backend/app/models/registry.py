"""Validated provider registry with secret-safe resolved status."""

from __future__ import annotations

import ipaddress
import json
import os
from collections.abc import Mapping
from enum import StrEnum
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

from app.models.contracts import Capability


class EligibleTask(StrEnum):
    ANALYSIS = "analysis"
    CLARIFICATION = "clarification"
    RESEARCH_PLANNING = "research_planning"
    DEBATE = "debate"
    IMPROVEMENTS = "improvements"
    SCORING = "scoring"


class ModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str = Field(min_length=1, max_length=256)
    enabled: bool = True
    capabilities: frozenset[Capability]
    eligible_tasks: frozenset[EligibleTask]
    priority: int | None = Field(default=None, ge=0, le=10000)
    max_context_tokens: int | None = Field(default=None, gt=0)
    max_output_tokens: int | None = Field(default=None, gt=0)
    quality_tier: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def check_eligibility(self) -> ModelConfig:
        if Capability.CHAT not in self.capabilities:
            raise ValueError("models assigned to tasks must support chat")
        return self


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._-]+$")
    protocol: str
    base_url: str = Field(min_length=1, max_length=2048)
    api_key_env: str = Field(
        min_length=1, max_length=128, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$"
    )
    account_group: str = Field(min_length=1, max_length=128)
    priority: int = Field(ge=0, le=10000)
    models: tuple[ModelConfig, ...] = Field(min_length=1)

    @field_validator("protocol")
    @classmethod
    def known_protocol(cls, value: str) -> str:
        if value != "openai_compatible":
            raise ValueError("unknown provider protocol")
        return value

    @model_validator(mode="after")
    def unique_model_ids(self) -> ProviderConfig:
        ids = [model.model_id for model in self.models]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate model IDs within provider")
        return self


class ProviderRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    providers: tuple[ProviderConfig, ...]

    @model_validator(mode="after")
    def unique_provider_ids(self) -> ProviderRegistry:
        ids = [provider.provider_id for provider in self.providers]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate provider IDs")
        return self

    @classmethod
    def from_json(cls, raw_json: str, *, allow_local: bool) -> ProviderRegistry:
        try:
            value = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ValueError("provider registry must be valid JSON") from exc
        if not isinstance(value, list):
            raise TypeError("provider registry must be a JSON array")
        registry = cls(
            providers=tuple(ProviderConfig.model_validate(item) for item in value)
        )
        for provider in registry.providers:
            _validate_base_url(provider.base_url, allow_local=allow_local)
        return registry

    def redacted_status(
        self,
        secrets: Mapping[str, SecretStr | str | None],
        *,
        environment: Mapping[str, str] | None = None,
    ) -> list[dict[str, object]]:
        environ = os.environ if environment is None else environment
        secret_values: dict[str, str] = {}
        for name, value in secrets.items():
            if isinstance(value, SecretStr):
                secret_values[name] = value.get_secret_value()
            elif value is not None:
                secret_values[name] = value
        statuses: list[dict[str, object]] = []
        for provider in sorted(
            self.providers, key=lambda item: (item.priority, item.provider_id)
        ):
            secret = secret_values.get(
                provider.api_key_env, environ.get(provider.api_key_env, "")
            )
            key_present = bool(secret)
            for model in sorted(
                provider.models,
                key=lambda item: (
                    item.priority if item.priority is not None else provider.priority,
                    item.model_id,
                ),
            ):
                enabled = model.enabled and key_present
                status: dict[str, object] = {
                    "provider_id": provider.provider_id,
                    "protocol": provider.protocol,
                    "base_url": provider.base_url,
                    "account_group": provider.account_group,
                    "priority": model.priority
                    if model.priority is not None
                    else provider.priority,
                    "model_id": model.model_id,
                    "enabled": enabled,
                    "configured_enabled": model.enabled,
                    "key_present": key_present,
                    "disabled_reason": None
                    if enabled
                    else ("missing_key" if model.enabled else "disabled_by_config"),
                    "capabilities": sorted(
                        capability.value for capability in model.capabilities
                    ),
                    "eligible_tasks": sorted(
                        task.value for task in model.eligible_tasks
                    ),
                    "max_context_tokens": model.max_context_tokens,
                    "max_output_tokens": model.max_output_tokens,
                    "quality_tier": model.quality_tier,
                }
                statuses.append(status)
        return statuses


def _validate_base_url(base_url: str, *, allow_local: bool) -> None:
    parsed = urlsplit(base_url)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(
            "provider URL must not contain credentials, query, or fragment"
        )
    host = parsed.hostname
    if not host:
        raise ValueError("provider URL must include a hostname")
    local = host.lower() in {"localhost", "localhost.localdomain"}
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        local = local or not address.is_global
    if local and not allow_local:
        raise ValueError("local provider URLs are allowed only in development or tests")
    if parsed.scheme != "https" and not (local and parsed.scheme == "http"):
        raise ValueError("non-local provider URLs must use HTTPS")
