"""Idea drafts and immutable version read routes."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.schemas.common import API_ERROR_RESPONSES
from app.schemas.ideas import IdeaCreate, IdeaPatch, IdeaResponse, IdeaVersionResponse
from app.services import ideas as idea_service

router = APIRouter(tags=["ideas"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]
_ETAG_PATTERN = re.compile(r'^"draft-(\d+)"$')


def _set_draft_etag(response: Response, revision: int) -> None:
    response.headers["ETag"] = f'"draft-{revision}"'


@router.post(
    "/ideas",
    response_model=IdeaResponse,
    status_code=201,
    responses=API_ERROR_RESPONSES,
)
async def create_idea(
    payload: IdeaCreate,
    response: Response,
    session: SessionDep,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> IdeaResponse:
    idea = await idea_service.create_idea(session, payload, idempotency_key)
    _set_draft_etag(response, idea.draft_revision)
    return idea


@router.get("/ideas", response_model=list[IdeaResponse], responses=API_ERROR_RESPONSES)
async def list_ideas(session: SessionDep) -> list[IdeaResponse]:
    return await idea_service.list_ideas(session)


@router.get(
    "/ideas/{idea_id}",
    response_model=IdeaResponse,
    responses=API_ERROR_RESPONSES,
)
async def get_idea(
    idea_id: str, response: Response, session: SessionDep
) -> IdeaResponse:
    idea = await idea_service.get_idea(session, idea_id)
    _set_draft_etag(response, idea.draft_revision)
    return idea


@router.patch(
    "/ideas/{idea_id}",
    response_model=IdeaResponse,
    responses=API_ERROR_RESPONSES,
)
async def patch_idea(
    idea_id: str,
    payload: IdeaPatch,
    response: Response,
    session: SessionDep,
    if_match: Annotated[str, Header(alias="If-Match", min_length=1, max_length=80)],
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=1, max_length=160)
    ],
) -> IdeaResponse:
    match = _ETAG_PATTERN.fullmatch(if_match)
    if match is None:
        raise HTTPException(status_code=422, detail="Invalid If-Match header")
    idea = await idea_service.update_idea(
        session,
        idea_id,
        payload,
        expected_revision=int(match.group(1)),
        idempotency_key=idempotency_key,
    )
    _set_draft_etag(response, idea.draft_revision)
    return idea


@router.get(
    "/ideas/{idea_id}/versions",
    response_model=list[IdeaVersionResponse],
    responses=API_ERROR_RESPONSES,
)
async def list_versions(idea_id: str, session: SessionDep) -> list[IdeaVersionResponse]:
    return await idea_service.list_versions(session, idea_id)


@router.get(
    "/versions/{version_id}",
    response_model=IdeaVersionResponse,
    responses=API_ERROR_RESPONSES,
)
async def get_version(version_id: str, session: SessionDep) -> IdeaVersionResponse:
    return await idea_service.get_version(session, version_id)
