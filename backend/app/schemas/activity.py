"""Safe persisted evaluation activity, event and usage responses."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.clarifications import ClarificationAnswerInput


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvaluationStatusRecord(StrictModel):
    evaluation_id: str
    idea_id: str
    status: str
    current_node: str | None
    budget: dict[str, int | float | str | bool | None]
    dispatch_count: int
    created_at: datetime
    updated_at: datetime


class EvaluationEventRecord(StrictModel):
    id: str
    sequence_number: int
    event_type: str
    summary: dict[str, Any]
    created_at: datetime


class EvaluationEventPage(StrictModel):
    evaluation_id: str
    events: list[EvaluationEventRecord]
    next_after: int
    has_more: bool


class ModelCallRecord(StrictModel):
    id: str
    attempt_number: int | None
    provider: str
    model: str
    account_group: str | None
    outcome: str
    error_kind: str | None
    latency_ms: int | None
    usage: dict[str, int]
    created_at: datetime


class ToolCallRecord(StrictModel):
    id: str
    tool_name: str
    outcome: str
    latency_ms: int | None
    limits: dict[str, int | float | str | bool | None]
    created_at: datetime


class EvaluationUsageRecord(StrictModel):
    evaluation_id: str
    status: str
    dispatch_count: int
    model_calls: list[ModelCallRecord]
    tool_calls: list[ToolCallRecord]
    input_tokens: int | None
    output_tokens: int | None
    token_total_is_partial: bool
    search_calls: int
    extraction_calls: int


class WorkflowActionResponse(StrictModel):
    evaluation_id: str
    thread_id: str
    status: str
    completed_nodes: list[str] = Field(default_factory=list)
    work_result: str | None = None
    pending_interrupt: dict[str, Any] | None = None
    idea_id: str | None = None
    pause_stage: str | None = None
    workflow_mode: Literal["skeleton", "evaluation"] = "skeleton"


class WorkflowActionInput(StrictModel):
    action: Literal["continue"] = "continue"


class WorkflowClarificationInput(StrictModel):
    round_id: str = Field(min_length=1, max_length=36)
    answers: list[ClarificationAnswerInput] = Field(min_length=1, max_length=5)
