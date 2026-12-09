"""Shared request, response, capability, and normalized failure contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Capability(StrEnum):
    CHAT = "chat"
    JSON_SCHEMA = "json_schema"
    TOOL_CALLING = "tool_calling"


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ModelMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: MessageRole
    content: str


class ToolDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")
    description: str = ""
    parameters: dict[str, Any]


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ModelRequest:
    messages: list[ModelMessage]
    required_capabilities: frozenset[Capability] = field(
        default_factory=lambda: frozenset({Capability.CHAT})
    )
    output_model: type[BaseModel] | None = None
    tools: list[ToolDefinition] = field(default_factory=list)
    max_output_tokens: int | None = None
    temperature: float | None = None


@dataclass(frozen=True)
class ModelUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class ModelResponse:
    provider_id: str
    model_id: str
    content: str | None
    account_group: str | None = None
    structured_output: BaseModel | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    finish_reason: str | None = None
    usage: ModelUsage = field(default_factory=ModelUsage)


class ProviderErrorKind(StrEnum):
    RATE_LIMIT = "rate_limit"
    QUOTA_EXHAUSTED = "quota_exhausted"
    AUTHENTICATION = "authentication"
    MODEL_NOT_FOUND = "model_not_found"
    UNSUPPORTED = "unsupported"
    INVALID_REQUEST = "invalid_request"
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    SERVER = "server"
    INVALID_OUTPUT = "invalid_output"


class ProviderFailure(Exception):
    """Safe normalized provider error; deliberately excludes raw bodies/headers."""

    def __init__(
        self,
        kind: ProviderErrorKind,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        self.kind = kind
        self.message = message
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)
