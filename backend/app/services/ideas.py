"""Draft and immutable version operations for user-provided ideas."""

import hashlib
import json
import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.db.base import utc_now
from app.db.models.domain import Idea, IdeaVersion, MutationReceipt
from app.db.models.domain import IdeaContext as IdeaContextRecord
from app.schemas.ideas import (
    IdeaContext,
    IdeaCreate,
    IdeaPatch,
    IdeaResponse,
    IdeaVersionResponse,
)

_IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,160}$")


def _validate_idempotency_key(value: str) -> None:
    if not _IDEMPOTENCY_PATTERN.fullmatch(value):
        raise HTTPException(status_code=422, detail="Invalid idempotency key")


def _request_hash(operation: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"operation": operation, "payload": payload},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _context_data(context: IdeaContext) -> dict[str, Any]:
    return context.model_dump(mode="json")


def _idea_response(idea: Idea, context: IdeaContextRecord | None) -> IdeaResponse:
    return IdeaResponse(
        id=idea.id,
        title=idea.title,
        description=(idea.current_draft or {}).get("description", ""),
        idea_type=idea.idea_type,
        status=idea.status,
        draft_revision=idea.draft_revision,
        context=IdeaContext.model_validate(context.fields_json if context else {}),
        created_at=idea.created_at,
        updated_at=idea.updated_at,
    )


def _version_response(version: IdeaVersion) -> IdeaVersionResponse:
    return IdeaVersionResponse.model_validate(version, from_attributes=True)


async def _get_receipt(
    session: AsyncSession,
    *,
    key: str,
    operation: str,
    request_hash: str,
) -> IdeaResponse | None:
    receipt = await session.scalar(
        select(MutationReceipt).where(MutationReceipt.idempotency_key == key)
    )
    if receipt is None:
        return None
    if receipt.operation != operation or receipt.request_hash != request_hash:
        raise HTTPException(status_code=409, detail="Idempotency key conflict")
    return IdeaResponse.model_validate(receipt.response_snapshot)


def _record_receipt(
    session: AsyncSession,
    *,
    key: str,
    operation: str,
    request_hash: str,
    response: IdeaResponse,
) -> None:
    session.add(
        MutationReceipt(
            idempotency_key=key,
            operation=operation,
            request_hash=request_hash,
            resource_id=response.id,
            response_snapshot=response.model_dump(mode="json"),
        )
    )


async def create_idea(
    session: AsyncSession, payload: IdeaCreate, idempotency_key: str
) -> IdeaResponse:
    _validate_idempotency_key(idempotency_key)
    data = payload.model_dump(mode="json")
    operation = "ideas:create"
    body_hash = _request_hash(operation, data)
    replay = await _get_receipt(
        session,
        key=idempotency_key,
        operation=operation,
        request_hash=body_hash,
    )
    if replay:
        return replay

    idea = Idea(
        title=payload.title.strip(),
        idea_type=payload.idea_type,
        current_draft={"description": payload.description.strip()},
    )
    session.add(idea)
    await session.flush()
    context = IdeaContextRecord(
        idea_id=idea.id,
        fields_json=_context_data(payload.context),
        certainty_status="contains_not_sure"
        if any(
            field.get("certainty") == "not_sure"
            for field in _context_data(payload.context).values()
            if isinstance(field, dict)
        )
        else "provided",
    )
    session.add(context)
    await session.flush()

    original = IdeaVersion(
        idea_id=idea.id,
        version_number=1,
        kind="original",
        snapshot={
            "title": idea.title,
            "description": idea.current_draft["description"],
            "idea_type": idea.idea_type,
            "context": _context_data(payload.context),
        },
    )
    session.add(original)
    await session.flush()
    response = _idea_response(idea, context)
    _record_receipt(
        session,
        key=idempotency_key,
        operation=operation,
        request_hash=body_hash,
        response=response,
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        replay = await _get_receipt(
            session,
            key=idempotency_key,
            operation=operation,
            request_hash=body_hash,
        )
        if replay:
            return replay
        raise HTTPException(
            status_code=409, detail="Create request conflicts"
        ) from None
    return response


async def list_ideas(session: AsyncSession) -> list[IdeaResponse]:
    ideas = list(
        (
            await session.scalars(
                select(Idea).order_by(Idea.updated_at.desc(), Idea.id)
            )
        ).all()
    )
    if not ideas:
        return []
    contexts = {
        context.idea_id: context
        for context in (
            await session.scalars(
                select(IdeaContextRecord).where(
                    IdeaContextRecord.idea_id.in_([idea.id for idea in ideas])
                )
            )
        ).all()
    }
    return [_idea_response(idea, contexts.get(idea.id)) for idea in ideas]


async def get_idea(session: AsyncSession, idea_id: str) -> IdeaResponse:
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    context = await session.get(IdeaContextRecord, idea_id)
    return _idea_response(idea, context)


async def update_idea(
    session: AsyncSession,
    idea_id: str,
    payload: IdeaPatch,
    *,
    expected_revision: int,
    idempotency_key: str,
) -> IdeaResponse:
    _validate_idempotency_key(idempotency_key)
    operation = f"ideas:{idea_id}:patch"
    data = payload.model_dump(mode="json", exclude_unset=True)
    body_hash = _request_hash(operation, {"patch": data, "if_match": expected_revision})
    replay = await _get_receipt(
        session,
        key=idempotency_key,
        operation=operation,
        request_hash=body_hash,
    )
    if replay:
        return replay

    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    if idea.draft_revision != expected_revision:
        raise HTTPException(status_code=409, detail="Draft revision conflict")
    if not payload.model_fields_set:
        raise HTTPException(status_code=422, detail="Patch has no fields")

    context = await session.get(IdeaContextRecord, idea_id)
    if "title" in payload.model_fields_set and payload.title is not None:
        idea.title = payload.title.strip()
    if "description" in payload.model_fields_set and payload.description is not None:
        draft = dict(idea.current_draft or {})
        draft["description"] = payload.description.strip()
        idea.current_draft = draft
    if "idea_type" in payload.model_fields_set:
        idea.idea_type = payload.idea_type

    if "context" in payload.model_fields_set:
        context_fields = _context_data(payload.context or IdeaContext())
        if context is None:
            context = IdeaContextRecord(idea_id=idea_id, fields_json=context_fields)
            session.add(context)
        else:
            context.fields_json = context_fields
        context.certainty_status = (
            "contains_not_sure"
            if any(
                field.get("certainty") == "not_sure"
                for field in context_fields.values()
                if isinstance(field, dict)
            )
            else "provided"
        )

    idea.updated_at = utc_now()
    try:
        await session.flush()
    except StaleDataError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Draft revision conflict") from None

    response = _idea_response(idea, context)
    _record_receipt(
        session,
        key=idempotency_key,
        operation=operation,
        request_hash=body_hash,
        response=response,
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        replay = await _get_receipt(
            session,
            key=idempotency_key,
            operation=operation,
            request_hash=body_hash,
        )
        if replay:
            return replay
        raise HTTPException(
            status_code=409, detail="Update request conflicts"
        ) from None
    return response


async def list_versions(
    session: AsyncSession, idea_id: str
) -> list[IdeaVersionResponse]:
    if await session.get(Idea, idea_id) is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    versions = await session.scalars(
        select(IdeaVersion)
        .where(IdeaVersion.idea_id == idea_id)
        .order_by(IdeaVersion.version_number)
    )
    return [_version_response(version) for version in versions.all()]


async def get_version(session: AsyncSession, version_id: str) -> IdeaVersionResponse:
    version = await session.get(IdeaVersion, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found")
    return _version_response(version)
