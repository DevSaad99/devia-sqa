"""Public research submission and evidence retrieval endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.schemas.common import API_ERROR_RESPONSES
from app.schemas.research import ResearchRequest, ResearchResponse
from app.services.research import get_latest_research, run_research

router = APIRouter(tags=["research"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get(
    "/ideas/{idea_id}/research",
    response_model=ResearchResponse,
    responses=API_ERROR_RESPONSES,
)
async def latest_research(idea_id: str, session: SessionDep) -> ResearchResponse:
    return await get_latest_research(session, idea_id)


@router.post(
    "/ideas/{idea_id}/research",
    response_model=ResearchResponse,
    responses=API_ERROR_RESPONSES,
)
async def submit_research(
    idea_id: str,
    payload: ResearchRequest,
    session: SessionDep,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> ResearchResponse:
    return await run_research(session, idea_id, idempotency_key, payload)
