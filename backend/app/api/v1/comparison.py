"""Saved differentiation matrix endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.schemas.common import API_ERROR_RESPONSES
from app.schemas.comparison import ComparisonUpdateRequest, DifferentiationResponse
from app.services.comparison import get_differentiation, save_differentiation

router = APIRouter(tags=["differentiation"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get(
    "/ideas/{idea_id}/differentiation",
    response_model=DifferentiationResponse,
    responses=API_ERROR_RESPONSES,
)
async def read_differentiation(
    idea_id: str, session: SessionDep
) -> DifferentiationResponse:
    return await get_differentiation(session, idea_id)


@router.put(
    "/ideas/{idea_id}/differentiation",
    response_model=DifferentiationResponse,
    responses=API_ERROR_RESPONSES,
)
async def update_differentiation(
    idea_id: str,
    payload: ComparisonUpdateRequest,
    session: SessionDep,
) -> DifferentiationResponse:
    return await save_differentiation(session, idea_id, payload)
