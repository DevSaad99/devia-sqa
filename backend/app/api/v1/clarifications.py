"""Context completeness and persisted clarification endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.schemas.clarifications import (
    ClarificationAnswersInput,
    ClarificationRoundResponse,
    MissingContextResponse,
)
from app.schemas.common import API_ERROR_RESPONSES
from app.services import clarifications as clarification_service

router = APIRouter(tags=["clarifications"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get(
    "/ideas/{idea_id}/context-status",
    response_model=MissingContextResponse,
    responses=API_ERROR_RESPONSES,
)
async def context_status(idea_id: str, session: SessionDep) -> MissingContextResponse:
    return await clarification_service.missing_context(session, idea_id)


@router.post(
    "/ideas/{idea_id}/clarifications",
    response_model=ClarificationRoundResponse,
    status_code=201,
    responses=API_ERROR_RESPONSES,
)
async def create_clarification_round(
    idea_id: str, session: SessionDep, response: Response
) -> ClarificationRoundResponse:
    result = await clarification_service.create_or_get_round(session, idea_id)
    response.status_code = 201 if result.status == "open" else 200
    return result


@router.get(
    "/clarifications/{round_id}",
    response_model=ClarificationRoundResponse,
    responses=API_ERROR_RESPONSES,
)
async def read_clarification_round(
    round_id: str, session: SessionDep
) -> ClarificationRoundResponse:
    return await clarification_service.get_round(session, round_id)


@router.put(
    "/clarifications/{round_id}/answers",
    response_model=ClarificationRoundResponse,
    responses=API_ERROR_RESPONSES,
)
async def save_clarification_answers(
    round_id: str, payload: ClarificationAnswersInput, session: SessionDep
) -> ClarificationRoundResponse:
    return await clarification_service.save_answers(session, round_id, payload.answers)
