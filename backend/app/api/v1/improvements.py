"""Concern-linked improvement and confirmed revision endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.db.models.domain import EvaluationSession, RevisionDraft
from app.schemas.common import API_ERROR_RESPONSES
from app.schemas.improvements import (
    ConfirmedRevisionResponse,
    ImprovementBatchResponse,
    ImprovementDecisionInput,
    ImprovementRecord,
    RevisionDraftRecord,
    RevisionDraftRequest,
)
from app.services import improvements as improvement_service
from app.workflows.evaluation import EvaluationWorkflow

router = APIRouter(tags=["improvements and revisions"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


class GenerateImprovementsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=6, ge=1, le=12)


@router.get(
    "/ideas/{idea_id}/improvements",
    response_model=ImprovementBatchResponse,
    responses=API_ERROR_RESPONSES,
)
async def read_improvements(
    idea_id: str, session: SessionDep
) -> ImprovementBatchResponse:
    return await improvement_service.get_improvements(session, idea_id)


@router.post(
    "/ideas/{idea_id}/improvements",
    response_model=ImprovementBatchResponse,
    responses=API_ERROR_RESPONSES,
)
async def create_improvements(
    idea_id: str,
    payload: GenerateImprovementsRequest,
    session: SessionDep,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> ImprovementBatchResponse:
    return await improvement_service.generate_improvements(
        session, idea_id, idempotency_key, count=payload.count
    )


@router.put(
    "/improvements/{improvement_id}/decision",
    response_model=ImprovementRecord,
    responses=API_ERROR_RESPONSES,
)
async def save_improvement_decision(
    improvement_id: str,
    payload: ImprovementDecisionInput,
    session: SessionDep,
) -> ImprovementRecord:
    return await improvement_service.save_improvement_decision(
        session, improvement_id, payload
    )


@router.post(
    "/ideas/{idea_id}/revision-drafts",
    response_model=RevisionDraftRecord,
    responses=API_ERROR_RESPONSES,
)
async def create_revision_draft(
    idea_id: str,
    payload: RevisionDraftRequest,
    session: SessionDep,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> RevisionDraftRecord:
    return await improvement_service.create_revision_draft(
        session, idea_id, idempotency_key, payload
    )


@router.get(
    "/ideas/{idea_id}/revision-drafts/latest",
    response_model=RevisionDraftRecord,
    responses=API_ERROR_RESPONSES,
)
async def read_latest_revision_draft(
    idea_id: str, session: SessionDep
) -> RevisionDraftRecord:
    return await improvement_service.get_latest_revision_draft(session, idea_id)


@router.get(
    "/revision-drafts/{revision_id}",
    response_model=RevisionDraftRecord,
    responses=API_ERROR_RESPONSES,
)
async def read_revision_draft(
    revision_id: str, session: SessionDep
) -> RevisionDraftRecord:
    return await improvement_service.get_revision_draft(session, revision_id)


@router.post(
    "/revision-drafts/{revision_id}/confirm",
    response_model=ConfirmedRevisionResponse,
    responses=API_ERROR_RESPONSES,
)
async def confirm_revision_draft(
    revision_id: str,
    session: SessionDep,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> ConfirmedRevisionResponse:
    result = await improvement_service.confirm_revision_draft(
        session, revision_id, idempotency_key
    )
    revision = await session.get(RevisionDraft, revision_id)
    if revision is not None:
        evaluation = await session.scalar(
            select(EvaluationSession)
            .where(
                EvaluationSession.idea_id == revision.idea_id,
                EvaluationSession.status == "waiting_for_revision_confirmation",
            )
            .order_by(EvaluationSession.created_at.desc(), EvaluationSession.id.desc())
        )
        if (
            evaluation is not None
            and (evaluation.budget or {}).get("workflow_mode") == "evaluation"
            and (evaluation.budget or {}).get("revision_draft_id") == revision.id
        ):
            await EvaluationWorkflow().resume_evaluation(evaluation.id, "continue")
    return result
