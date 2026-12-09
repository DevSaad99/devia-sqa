"""Persist finding-scoped discussion, evidence links, and status history."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.domain import (
    ClaimEvidence,
    DebateThread,
    Finding,
    FindingRevision,
    ResearchQuery,
    SourceSnapshot,
)
from app.db.models.domain import (
    DebateMessage as DebateMessageRecord,
)
from app.schemas.debates import (
    DebateEvidence,
    DebateFinding,
    DebateMessage,
    DebateMessageInput,
    FindingDebateResponse,
    FindingRevisionRecord,
)


def _fingerprint(payload: DebateMessageInput) -> str:
    canonical = json.dumps(
        payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _load_finding(session: AsyncSession, finding_id: str) -> Finding:
    finding = await session.get(Finding, finding_id)
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    return finding


async def _latest_query_id(session: AsyncSession, finding: Finding) -> str | None:
    return await session.scalar(
        select(ResearchQuery.id)
        .where(ResearchQuery.evaluation_id == finding.evaluation_id)
        .order_by(ResearchQuery.created_at.desc(), ResearchQuery.id.desc())
    )


async def get_finding_debate(
    session: AsyncSession, finding_id: str
) -> FindingDebateResponse:
    finding = await _load_finding(session, finding_id)
    thread = await session.scalar(
        select(DebateThread).where(DebateThread.finding_id == finding_id)
    )
    messages = []
    history = []
    if thread is not None:
        messages = list(
            (
                await session.scalars(
                    select(DebateMessageRecord)
                    .where(DebateMessageRecord.thread_id == thread.id)
                    .order_by(DebateMessageRecord.created_at, DebateMessageRecord.id)
                )
            ).all()
        )
        history = list(
            (
                await session.scalars(
                    select(FindingRevision)
                    .where(FindingRevision.finding_id == finding_id)
                    .order_by(FindingRevision.created_at, FindingRevision.id)
                )
            ).all()
        )

    query_id = await _latest_query_id(session, finding)
    evidence_rows = []
    if query_id is not None:
        evidence_rows = list(
            (
                await session.execute(
                    select(ClaimEvidence, SourceSnapshot)
                    .join(
                        SourceSnapshot,
                        ClaimEvidence.snapshot_id == SourceSnapshot.id,
                    )
                    .where(
                        ClaimEvidence.finding_id == finding_id,
                        SourceSnapshot.research_query_id == query_id,
                    )
                    .order_by(SourceSnapshot.retrieved_at.desc(), SourceSnapshot.id)
                )
            ).all()
        )

    return FindingDebateResponse(
        finding=DebateFinding(
            id=finding.id,
            finding_type=finding.finding_type,
            title=finding.title,
            explanation=finding.explanation,
            why_it_matters=str(finding.provenance.get("why_it_matters", "")),
            status=finding.status,
            revision_number=finding.revision_number,
            provenance=finding.provenance,
        ),
        thread_id=thread.id if thread else None,
        messages=[
            DebateMessage(
                id=message.id,
                speaker=message.speaker,
                content=message.content,
                evidence_refs=message.evidence_refs or [],
                created_at=message.created_at,
            )
            for message in messages
        ],
        history=[
            FindingRevisionRecord(
                id=revision.id,
                previous_status=revision.previous_status,
                new_status=revision.new_status,
                rationale=revision.rationale,
                source_refs=revision.source_refs or [],
                provenance=revision.provenance or {},
                created_at=revision.created_at,
            )
            for revision in history
        ],
        available_evidence=[
            DebateEvidence(
                snapshot_id=snapshot.id,
                title=snapshot.title,
                url=snapshot.original_url or "",
                retrieved_at=snapshot.retrieved_at,
                excerpt=claim.excerpt,
                support_status=claim.support_status,
            )
            for claim, snapshot in evidence_rows
        ],
    )


async def submit_finding_debate(
    session: AsyncSession,
    finding_id: str,
    idempotency_key: str,
    payload: DebateMessageInput,
) -> FindingDebateResponse:
    if not idempotency_key or len(idempotency_key) > 160:
        raise HTTPException(status_code=422, detail="Invalid idempotency key")
    finding = await _load_finding(session, finding_id)
    fingerprint = _fingerprint(payload)
    thread = await session.scalar(
        select(DebateThread).where(DebateThread.finding_id == finding_id)
    )
    if thread is None:
        thread = DebateThread(finding_id=finding_id)
        session.add(thread)
        await session.flush()

    prior = await session.scalar(
        select(DebateMessageRecord).where(
            DebateMessageRecord.thread_id == thread.id,
            DebateMessageRecord.speaker == "user",
            DebateMessageRecord.idempotency_key == idempotency_key,
        )
    )
    if prior is not None:
        if prior.request_fingerprint != fingerprint:
            raise HTTPException(
                status_code=409,
                detail="Discussion request key was already used with different content",
            )
        await session.rollback()
        return await get_finding_debate(session, finding_id)

    query_id = await _latest_query_id(session, finding)
    evidence_by_id: dict[str, tuple[ClaimEvidence, SourceSnapshot]] = {}
    if payload.evidence_refs:
        if query_id is None:
            raise HTTPException(
                status_code=422,
                detail="Evidence must be linked to this finding's latest research run",
            )
        rows = list(
            (
                await session.execute(
                    select(ClaimEvidence, SourceSnapshot)
                    .join(
                        SourceSnapshot,
                        ClaimEvidence.snapshot_id == SourceSnapshot.id,
                    )
                    .where(
                        ClaimEvidence.finding_id == finding_id,
                        SourceSnapshot.research_query_id == query_id,
                        SourceSnapshot.id.in_(payload.evidence_refs),
                    )
                )
            ).all()
        )
        evidence_by_id = {snapshot.id: (claim, snapshot) for claim, snapshot in rows}
        if set(evidence_by_id) != set(payload.evidence_refs):
            raise HTTPException(
                status_code=422,
                detail="Attached sources must be linked to this finding in the latest research run",
            )

    if payload.proposed_status is not None:
        if payload.expected_revision != finding.revision_number:
            raise HTTPException(
                status_code=409,
                detail="Finding changed since it was opened. Reload before updating its status.",
            )
        if not any(
            claim.support_status in {"supporting", "contradicting"}
            for claim, _snapshot in evidence_by_id.values()
        ):
            raise HTTPException(
                status_code=422,
                detail="A status update needs evidence already assessed as supporting or contradicting this finding",
            )

    user_message = DebateMessageRecord(
        thread_id=thread.id,
        speaker="user",
        content=payload.content.strip(),
        evidence_refs=payload.evidence_refs,
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
    )
    session.add(user_message)
    await session.flush()

    previous_status = finding.status
    changed = (
        payload.proposed_status is not None
        and payload.proposed_status != previous_status
    )
    if changed:
        result = await session.execute(
            update(Finding)
            .where(
                Finding.id == finding_id,
                Finding.revision_number == payload.expected_revision,
            )
            .values(
                status=payload.proposed_status,
                revision_number=Finding.revision_number + 1,
                updated_at=datetime.now(UTC),
            )
        )
        if result.rowcount != 1:
            await session.rollback()
            raise HTTPException(
                status_code=409,
                detail="Finding changed since it was opened. Reload before updating its status.",
            )
        evidence_statuses = {
            snapshot_id: claim.support_status
            for snapshot_id, (claim, _snapshot) in evidence_by_id.items()
        }
        session.add(
            FindingRevision(
                finding_id=finding_id,
                previous_status=previous_status,
                new_status=payload.proposed_status,
                rationale=payload.rationale.strip() if payload.rationale else None,
                source_refs=payload.evidence_refs,
                provenance={
                    "basis": "user_provided",
                    "user_message_id": user_message.id,
                    "expected_revision": payload.expected_revision,
                    "new_revision": payload.expected_revision + 1,
                    "evidence_statuses": evidence_statuses,
                },
            )
        )
        finding.status = payload.proposed_status
        response_text = (
            f"The finding status changed from {previous_status} to {finding.status} "
            "at your request. The rationale and linked evidence are recorded as your decision."
        )
        thread.outcome = "status_updated"
    elif payload.proposed_status is not None:
        response_text = (
            f"The finding is already marked {finding.status}. No new status change was made. "
            "Your rationale and linked evidence were recorded for review."
        )
        thread.outcome = "unchanged"
    elif payload.intent == "why":
        explanation = str(finding.provenance.get("why_it_matters", ""))
        response_text = (
            f"This finding was raised because {finding.explanation} "
            + (f"It matters because {explanation} " if explanation else "")
            + f"Its current status is {finding.status}. This summary uses the saved finding record."
        )
        thread.outcome = "unchanged"
    else:
        evidence_note = (
            f" {len(payload.evidence_refs)} source reference(s) were attached to this finding."
            if payload.evidence_refs
            else ""
        )
        response_text = (
            f"Your context was recorded for this finding.{evidence_note} "
            f"The status remains {finding.status} because no status change was requested."
        )
        thread.outcome = "unchanged"

    session.add(
        DebateMessageRecord(
            thread_id=thread.id,
            speaker="assistant",
            content=response_text,
            evidence_refs=payload.evidence_refs,
        )
    )
    thread.updated_at = datetime.now(UTC)
    await session.commit()
    return await get_finding_debate(session, finding_id)
