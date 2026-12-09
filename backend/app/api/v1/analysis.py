"""Idea analysis read and submit endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.schemas.analysis import AnalysisResponse
from app.schemas.common import API_ERROR_RESPONSES
from app.services import analysis as analysis_service

router = APIRouter(tags=["analysis"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get(
    "/ideas/{idea_id}/analysis",
    response_model=AnalysisResponse,
    responses=API_ERROR_RESPONSES,
)
async def latest_analysis(idea_id: str, session: SessionDep) -> AnalysisResponse:
    return await analysis_service.get_latest_analysis(session, idea_id)


@router.post(
    "/ideas/{idea_id}/analysis",
    response_model=AnalysisResponse,
    responses=API_ERROR_RESPONSES,
)
async def submit_analysis(
    idea_id: str,
    session: SessionDep,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> AnalysisResponse:
    return await analysis_service.run_analysis(session, idea_id, idempotency_key)
