"""Finding-scoped discussion and status update endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.schemas.common import API_ERROR_RESPONSES
from app.schemas.debates import DebateMessageInput, FindingDebateResponse
from app.services.debates import get_finding_debate, submit_finding_debate

router = APIRouter(tags=["finding debate"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get(
    "/findings/{finding_id}/debate",
    response_model=FindingDebateResponse,
    responses=API_ERROR_RESPONSES,
)
async def read_finding_debate(
    finding_id: str, session: SessionDep
) -> FindingDebateResponse:
    return await get_finding_debate(session, finding_id)


@router.post(
    "/findings/{finding_id}/debate",
    response_model=FindingDebateResponse,
    responses=API_ERROR_RESPONSES,
)
async def add_finding_debate_message(
    finding_id: str,
    payload: DebateMessageInput,
    session: SessionDep,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> FindingDebateResponse:
    return await submit_finding_debate(session, finding_id, idempotency_key, payload)
