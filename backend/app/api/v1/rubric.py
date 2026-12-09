"""Readiness scoring and validation suggestion endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.schemas.common import API_ERROR_RESPONSES
from app.schemas.rubric import RubricRunResponse
from app.services.rubric import get_latest_rubric, score_versions

router = APIRouter(tags=["rubric and validation"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get(
    "/ideas/{idea_id}/rubric",
    response_model=RubricRunResponse,
    responses=API_ERROR_RESPONSES,
)
async def read_latest_rubric(idea_id: str, session: SessionDep) -> RubricRunResponse:
    return await get_latest_rubric(session, idea_id)


@router.post(
    "/ideas/{idea_id}/rubric",
    response_model=RubricRunResponse,
    responses=API_ERROR_RESPONSES,
)
async def create_rubric_run(
    idea_id: str,
    session: SessionDep,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> RubricRunResponse:
    return await score_versions(session, idea_id, idempotency_key)
