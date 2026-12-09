"""Persisted evaluation status, event replay, usage and checkpoint controls."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import SessionFactory, get_session
from app.db.models.domain import EvaluationSession
from app.schemas.activity import (
    EvaluationEventPage,
    EvaluationStatusRecord,
    EvaluationUsageRecord,
    WorkflowActionResponse,
    WorkflowClarificationInput,
)
from app.schemas.common import API_ERROR_RESPONSES
from app.services.activity import (
    get_evaluation_events,
    get_evaluation_status,
    get_evaluation_usage,
)
from app.workflows.evaluation import EvaluationWorkflow
from app.workflows.skeleton import DurableWorkflow, WorkflowStateError

router = APIRouter(tags=["evaluation activity"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.post(
    "/ideas/{idea_id}/evaluations",
    response_model=WorkflowActionResponse,
    status_code=202,
    responses=API_ERROR_RESPONSES,
)
async def start_idea_evaluation(
    idea_id: str,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> WorkflowActionResponse:
    run = await EvaluationWorkflow().start_evaluation(idea_id, idempotency_key)
    return WorkflowActionResponse.model_validate(run.model_dump())


@router.post(
    "/evaluations/{evaluation_id}/clarifications",
    response_model=WorkflowActionResponse,
    responses=API_ERROR_RESPONSES,
)
async def submit_workflow_clarifications(
    evaluation_id: str, payload: WorkflowClarificationInput
) -> WorkflowActionResponse:
    try:
        run = await EvaluationWorkflow().submit_clarifications(
            evaluation_id, payload.round_id, payload.answers
        )
    except WorkflowStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return WorkflowActionResponse.model_validate(run.model_dump())


@router.get(
    "/evaluations/{evaluation_id}",
    response_model=EvaluationStatusRecord,
    responses=API_ERROR_RESPONSES,
)
async def read_evaluation(
    evaluation_id: str, session: SessionDep
) -> EvaluationStatusRecord:
    return await get_evaluation_status(session, evaluation_id)


@router.get(
    "/evaluations/{evaluation_id}/events",
    response_model=EvaluationEventPage,
    responses=API_ERROR_RESPONSES,
)
async def replay_evaluation_events(
    evaluation_id: str,
    session: SessionDep,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> EvaluationEventPage:
    return await get_evaluation_events(session, evaluation_id, after=after, limit=limit)


@router.get(
    "/evaluations/{evaluation_id}/usage",
    response_model=EvaluationUsageRecord,
    responses=API_ERROR_RESPONSES,
)
async def read_evaluation_usage(
    evaluation_id: str, session: SessionDep
) -> EvaluationUsageRecord:
    return await get_evaluation_usage(session, evaluation_id)


@router.post(
    "/evaluations/{evaluation_id}/resume",
    response_model=WorkflowActionResponse,
    responses=API_ERROR_RESPONSES,
)
async def resume_evaluation(evaluation_id: str) -> WorkflowActionResponse:
    return await _workflow_action(evaluation_id, "continue")


@router.post(
    "/evaluations/{evaluation_id}/cancel",
    response_model=WorkflowActionResponse,
    responses=API_ERROR_RESPONSES,
)
async def cancel_evaluation(evaluation_id: str) -> WorkflowActionResponse:
    return await _workflow_action(evaluation_id, "cancel")


async def _workflow_action(
    evaluation_id: str, action: Literal["continue", "cancel"]
) -> WorkflowActionResponse:
    try:
        async with SessionFactory() as session:
            evaluation = await session.get(EvaluationSession, evaluation_id)
            full_workflow = (
                evaluation is not None
                and (evaluation.budget or {}).get("workflow_mode") == "evaluation"
            )
        if full_workflow:
            run = await EvaluationWorkflow().resume_evaluation(evaluation_id, action)
        else:
            run = await DurableWorkflow().resume(evaluation_id, action)
    except WorkflowStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return WorkflowActionResponse.model_validate(run.model_dump())
