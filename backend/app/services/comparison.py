"""Persist and read user-reviewed differentiation matrices."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.domain import (
    ComparisonFeature,
    ComparisonSubject,
    EvaluationSession,
    Idea,
    ResearchQuery,
    Source,
    SourceSnapshot,
)
from app.schemas.comparison import (
    ComparisonCell,
    ComparisonEvidence,
    ComparisonOption,
    ComparisonUpdateRequest,
    DifferentiationResponse,
)
from app.schemas.comparison import (
    ComparisonFeature as ComparisonFeatureResponse,
)


async def _latest_query(session: AsyncSession, idea_id: str) -> ResearchQuery:
    query = await session.scalar(
        select(ResearchQuery)
        .join(EvaluationSession, ResearchQuery.evaluation_id == EvaluationSession.id)
        .where(EvaluationSession.idea_id == idea_id)
        .order_by(ResearchQuery.created_at.desc(), ResearchQuery.id.desc())
    )
    if query is None:
        raise HTTPException(
            status_code=409, detail="Run public research before comparing alternatives"
        )
    return query


def _aware(value):
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _freshness(snapshot: SourceSnapshot) -> str:
    stale_after = _aware(snapshot.stale_after)
    return (
        "stale"
        if stale_after is not None and stale_after <= datetime.now(UTC)
        else "fresh"
    )


async def get_differentiation(
    session: AsyncSession, idea_id: str
) -> DifferentiationResponse:
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    query = await _latest_query(session, idea_id)
    snapshots = list(
        (
            await session.scalars(
                select(SourceSnapshot)
                .where(SourceSnapshot.research_query_id == query.id)
                .order_by(SourceSnapshot.retrieved_at.desc(), SourceSnapshot.id)
            )
        ).all()
    )
    source_ids = {snapshot.source_id for snapshot in snapshots}
    source_map = (
        {
            source.id: source
            for source in (
                await session.scalars(select(Source).where(Source.id.in_(source_ids)))
            ).all()
        }
        if source_ids
        else {}
    )
    latest_by_source: dict[str, SourceSnapshot] = {}
    for snapshot in snapshots:
        latest_by_source.setdefault(snapshot.source_id, snapshot)
    candidates = [
        ComparisonOption(
            source_id=source_id,
            label=source_map[source_id].title
            or source_map[source_id].domain
            or source_id,
            url=snapshot.original_url or source_map[source_id].canonical_url,
            snapshot_id=snapshot.id,
            retrieved_at=_aware(snapshot.retrieved_at),
            excerpt=snapshot.excerpt_text,
            extraction_status=snapshot.extraction_status,
            freshness_status=_freshness(snapshot),
        )
        for source_id, snapshot in latest_by_source.items()
        if source_id in source_map
    ]
    subjects = list(
        (
            await session.scalars(
                select(ComparisonSubject).where(
                    ComparisonSubject.evaluation_id == query.evaluation_id
                )
            )
        ).all()
    )
    subject_map = {subject.id: subject for subject in subjects}
    feature_rows = list(
        (
            await session.scalars(
                select(ComparisonFeature)
                .join(
                    ComparisonSubject,
                    ComparisonFeature.subject_id == ComparisonSubject.id,
                )
                .where(ComparisonSubject.evaluation_id == query.evaluation_id)
                .order_by(ComparisonFeature.feature_key, ComparisonSubject.id)
            )
        ).all()
    )
    evidence_ids = {
        ref for feature in feature_rows for ref in (feature.evidence_refs or [])
    }
    evidence_map = (
        {
            snapshot.id: snapshot
            for snapshot in (
                await session.scalars(
                    select(SourceSnapshot).where(SourceSnapshot.id.in_(evidence_ids))
                )
            ).all()
        }
        if evidence_ids
        else {}
    )
    features: dict[str, list[ComparisonCell]] = defaultdict(list)
    feature_keys: dict[str, str] = {}
    for item in feature_rows:
        subject = subject_map[item.subject_id]
        feature_keys[item.feature_key.casefold()] = item.feature_key
        source_id = subject.source_id
        evidence = None
        if item.evidence_refs:
            snapshot = evidence_map.get(item.evidence_refs[0])
            if snapshot is not None:
                source = source_map.get(snapshot.source_id) or await session.get(
                    Source, snapshot.source_id
                )
                evidence = ComparisonEvidence(
                    snapshot_id=snapshot.id,
                    title=snapshot.title or (source.title if source else None),
                    url=snapshot.original_url
                    or (source.canonical_url if source else ""),
                    retrieved_at=_aware(snapshot.retrieved_at),
                    excerpt=snapshot.excerpt_text,
                    extraction_status=snapshot.extraction_status,
                    freshness_status=_freshness(snapshot),
                )
        status = item.evidence_status
        basis = (
            "user_provided"
            if source_id is None and status in {"present", "absent"}
            else (
                "research"
                if status in {"present", "absent"}
                else "unknown"
                if status == "unknown"
                else "unchecked"
            )
        )
        features[item.feature_key].append(
            ComparisonCell(
                source_id=source_id,
                subject_label=subject.label,
                status=status,
                value=item.feature_value,
                basis=basis,
                evidence=evidence,
            )
        )
    return DifferentiationResponse(
        evaluation_id=query.evaluation_id,
        idea_label=idea.title,
        candidates=candidates,
        features=[
            ComparisonFeatureResponse(key=feature_keys[key.casefold()], cells=cells)
            for key, cells in features.items()
        ],
    )


async def save_differentiation(
    session: AsyncSession, idea_id: str, payload: ComparisonUpdateRequest
) -> DifferentiationResponse:
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    query = await _latest_query(session, idea_id)
    source_ids = {
        entry.source_id
        for feature in payload.features
        for entry in feature.entries
        if entry.source_id is not None
    }
    snapshots = list(
        (
            await session.scalars(
                select(SourceSnapshot).where(
                    SourceSnapshot.research_query_id == query.id
                )
            )
        ).all()
    )
    snapshot_map = {snapshot.id: snapshot for snapshot in snapshots}
    snapshots_by_source: dict[str, list[SourceSnapshot]] = defaultdict(list)
    for snapshot in snapshots:
        snapshots_by_source[snapshot.source_id].append(snapshot)
    if not source_ids.issubset(snapshots_by_source):
        raise HTTPException(
            status_code=422,
            detail="Comparison sources must come from the latest research run",
        )
    for feature in payload.features:
        for entry in feature.entries:
            if entry.evidence_snapshot_id is None:
                continue
            evidence = snapshot_map.get(entry.evidence_snapshot_id)
            if evidence is None or evidence.source_id != entry.source_id:
                raise HTTPException(
                    status_code=422,
                    detail="Evidence must belong to the selected source and latest research run",
                )

    await session.execute(
        delete(ComparisonSubject).where(
            ComparisonSubject.evaluation_id == query.evaluation_id
        )
    )
    label_by_source = (
        {
            source.id: source.title or source.domain or source.id
            for source in (
                await session.scalars(select(Source).where(Source.id.in_(source_ids)))
            ).all()
        }
        if source_ids
        else {}
    )
    subject_ids: dict[str | None, str] = {}
    subject_rows: dict[str | None, ComparisonSubject] = {}
    for source_id in [None, *sorted(source_ids)]:
        label = idea.title if source_id is None else label_by_source[source_id]
        subject = ComparisonSubject(
            evaluation_id=query.evaluation_id,
            label=label,
            subject_type="idea" if source_id is None else "candidate",
            source_id=source_id,
        )
        session.add(subject)
        await session.flush()
        subject_ids[source_id] = subject.id
        subject_rows[source_id] = subject
    for feature in payload.features:
        for entry in feature.entries:
            refs = [entry.evidence_snapshot_id] if entry.evidence_snapshot_id else []
            session.add(
                ComparisonFeature(
                    subject_id=subject_ids[entry.source_id],
                    feature_key=feature.key,
                    feature_value=entry.value.strip() if entry.value else None,
                    evidence_status=entry.status,
                    evidence_refs=refs,
                )
            )
    await session.commit()
    return await get_differentiation(session, idea_id)
