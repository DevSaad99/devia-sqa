"""Read-only evaluation status, event replay, and audited usage summaries."""

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.domain import (
    EvaluationEvent,
    EvaluationSession,
    LlmCall,
    LlmOperation,
    NodeRun,
    SessionDispatchCounter,
    ToolCall,
)
from app.schemas.activity import (
    EvaluationEventPage,
    EvaluationEventRecord,
    EvaluationStatusRecord,
    EvaluationUsageRecord,
    ModelCallRecord,
    ToolCallRecord,
)

_EVENT_SUMMARY_KEYS = {
    "action",
    "assessment_incomplete",
    "attempt_count",
    "completed",
    "event_count",
    "limitations",
    "model_id",
    "node",
    "candidate_count",
    "feature_count",
    "finding_count",
    "has_linked_evidence",
    "pause_reason",
    "provider_id",
    "question_count",
    "query_basis",
    "query_count",
    "reason",
    "research_status",
    "revision_skipped",
    "source_count",
    "status",
    "suggestion_count",
    "version_count",
}


async def _evaluation(session: AsyncSession, evaluation_id: str) -> EvaluationSession:
    evaluation = await session.get(EvaluationSession, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    return evaluation


def _primitive_mapping(
    value: dict[str, Any], *, allowed: set[str] | None = None
) -> dict[str, Any]:
    return {
        str(key): item
        for key, item in value.items()
        if (allowed is None or key in allowed)
        and isinstance(item, (int, float, str, bool, type(None)))
    }


async def get_evaluation_status(
    session: AsyncSession, evaluation_id: str
) -> EvaluationStatusRecord:
    evaluation = await _evaluation(session, evaluation_id)
    current_node = await session.scalar(
        select(NodeRun.node_key)
        .where(
            NodeRun.evaluation_id == evaluation_id,
            NodeRun.status == "running",
        )
        .order_by(NodeRun.started_at.desc(), NodeRun.id.desc())
        .limit(1)
    )
    if current_node is None:
        current_node = await session.scalar(
            select(NodeRun.node_key)
            .where(NodeRun.evaluation_id == evaluation_id)
            .order_by(NodeRun.updated_at.desc(), NodeRun.id.desc())
            .limit(1)
        )
    dispatch_count = await session.scalar(
        select(SessionDispatchCounter.dispatch_count).where(
            SessionDispatchCounter.session_key == evaluation_id
        )
    )
    return EvaluationStatusRecord(
        evaluation_id=evaluation.id,
        idea_id=evaluation.idea_id,
        status=evaluation.status,
        current_node=current_node,
        budget=_primitive_mapping(evaluation.budget or {}),
        dispatch_count=int(dispatch_count or 0),
        created_at=evaluation.created_at,
        updated_at=evaluation.updated_at,
    )


async def get_evaluation_events(
    session: AsyncSession,
    evaluation_id: str,
    *,
    after: int = 0,
    limit: int = 100,
) -> EvaluationEventPage:
    await _evaluation(session, evaluation_id)
    events = list(
        (
            await session.scalars(
                select(EvaluationEvent)
                .where(
                    EvaluationEvent.evaluation_id == evaluation_id,
                    EvaluationEvent.sequence_number > after,
                )
                .order_by(EvaluationEvent.sequence_number)
                .limit(limit + 1)
            )
        ).all()
    )
    has_more = len(events) > limit
    events = events[:limit]
    records = []
    for event in events:
        raw = event.summary if isinstance(event.summary, dict) else {}
        summary = _primitive_mapping(raw, allowed=_EVENT_SUMMARY_KEYS)
        limitations = raw.get("limitations")
        if isinstance(limitations, list):
            summary["limitations"] = [str(item)[:500] for item in limitations[:10]]
        records.append(
            EvaluationEventRecord(
                id=event.id,
                sequence_number=event.sequence_number,
                event_type=event.event_type,
                summary=summary,
                created_at=event.created_at,
            )
        )
    next_after = records[-1].sequence_number if records else after
    return EvaluationEventPage(
        evaluation_id=evaluation_id,
        events=records,
        next_after=next_after,
        has_more=has_more,
    )


async def get_evaluation_usage(
    session: AsyncSession, evaluation_id: str
) -> EvaluationUsageRecord:
    evaluation = await _evaluation(session, evaluation_id)
    dispatch_count = await session.scalar(
        select(SessionDispatchCounter.dispatch_count).where(
            SessionDispatchCounter.session_key == evaluation_id
        )
    )
    calls = list(
        (
            await session.scalars(
                select(LlmCall)
                .join(LlmOperation, LlmCall.operation_id == LlmOperation.id)
                .where(LlmOperation.session_key == evaluation_id)
                .order_by(LlmCall.created_at, LlmCall.id)
            )
        ).all()
    )
    tools = list(
        (
            await session.scalars(
                select(ToolCall)
                .where(ToolCall.evaluation_id == evaluation_id)
                .order_by(ToolCall.created_at, ToolCall.id)
            )
        ).all()
    )
    input_token_values = [call.usage.get("input_tokens") for call in calls]
    output_token_values = [call.usage.get("output_tokens") for call in calls]
    known_input = [value for value in input_token_values if isinstance(value, int)]
    known_output = [value for value in output_token_values if isinstance(value, int)]
    search_calls = sum("search" in call.tool_name.casefold() for call in tools)
    extraction_calls = sum(
        any(token in call.tool_name.casefold() for token in ("extract", "fetch"))
        for call in tools
    )
    return EvaluationUsageRecord(
        evaluation_id=evaluation_id,
        status=evaluation.status,
        dispatch_count=int(dispatch_count or 0),
        model_calls=[
            ModelCallRecord(
                id=call.id,
                attempt_number=call.attempt_number,
                provider=call.provider,
                model=call.model,
                account_group=call.account_group,
                outcome=call.outcome,
                error_kind=call.error_kind,
                latency_ms=call.latency_ms,
                usage={
                    key: value
                    for key, value in (call.usage or {}).items()
                    if key in {"input_tokens", "output_tokens"}
                    and isinstance(value, int)
                },
                created_at=call.created_at,
            )
            for call in calls
        ],
        tool_calls=[
            ToolCallRecord(
                id=call.id,
                tool_name=call.tool_name,
                outcome=call.outcome,
                latency_ms=call.latency_ms,
                limits=_primitive_mapping(call.limits or {}),
                created_at=call.created_at,
            )
            for call in tools
        ],
        input_tokens=sum(known_input) if known_input else None,
        output_tokens=sum(known_output) if known_output else None,
        token_total_is_partial=(
            any(value is None for value in input_token_values)
            or any(value is None for value in output_token_values)
        ),
        search_calls=search_calls,
        extraction_calls=extraction_calls,
    )
