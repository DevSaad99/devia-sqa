"""Persisted public research runs through the central ToolGateway."""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import settings
from app.db.models.domain import (
    ClaimEvidence,
    EvaluationSession,
    Finding,
    Idea,
    IdeaVersion,
    ResearchQuery,
    Source,
    SourceSnapshot,
    ToolCall,
)
from app.schemas.research import ResearchRequest, ResearchResponse, ResearchSource
from app.services.tavily_adapter import TavilyAdapter, canonical_public_url
from app.services.tool_gateway import RunBudget, ToolGateway, ToolUnavailable

_WORDS = re.compile(r"[a-z0-9]{3,}", re.IGNORECASE)
_NEGATION = re.compile(
    r"\b(no|not|never|without|neither|failed|cannot|can't|doesn't|isn't|won't)\b",
    re.IGNORECASE,
)
_STOP_WORDS = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "that",
    "this",
    "are",
    "was",
    "has",
    "have",
    "will",
    "can",
    "could",
    "would",
    "into",
    "their",
    "they",
    "about",
    "your",
    "you",
    "but",
    "its",
    "our",
    "how",
    "why",
    "what",
    "when",
    "where",
    "which",
    "more",
    "than",
    "some",
    "other",
    "there",
    "also",
    "each",
    "been",
    "being",
    "while",
    "only",
    "many",
    "any",
    "all",
    "one",
    "two",
    "may",
    "might",
    "should",
    "must",
    "through",
    "over",
    "under",
    "after",
    "before",
    "between",
    "within",
    "across",
    "along",
    "around",
    "such",
    "via",
    "based",
    "using",
    "used",
    "like",
    "just",
    "even",
    "well",
    "very",
    "same",
    "different",
    "good",
    "bad",
    "large",
    "small",
    "high",
    "low",
    "first",
    "last",
    "next",
    "best",
    "better",
}


def _fingerprint(payload: ResearchRequest) -> str:
    raw = json.dumps(
        payload.model_dump(mode="json"), ensure_ascii=False, sort_keys=True
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def _evidence_status(claim: str, excerpt: str) -> str | None:
    claim_words = set(_WORDS.findall(claim.lower())) - _STOP_WORDS
    excerpt_words = set(_WORDS.findall(excerpt.lower())) - _STOP_WORDS
    overlap = claim_words & excerpt_words
    ratio = len(overlap) / max(len(claim_words), 1)
    if len(overlap) < 2 or ratio < 0.25:
        return None
    if bool(_NEGATION.search(claim)) != bool(_NEGATION.search(excerpt)):
        return "contradicting"
    return "supporting" if ratio >= 0.9 else "candidate"


def _source_response(
    source: Source, snapshot: SourceSnapshot, evidence: dict[str, str]
) -> ResearchSource:
    retrieved_at = snapshot.retrieved_at
    if retrieved_at.tzinfo is None:
        retrieved_at = retrieved_at.replace(tzinfo=UTC)
    stale_after = snapshot.stale_after
    if stale_after is not None and stale_after.tzinfo is None:
        stale_after = stale_after.replace(tzinfo=UTC)
    stale = stale_after is not None and stale_after <= datetime.now(UTC)
    return ResearchSource(
        id=source.id,
        title=snapshot.title or source.title,
        original_url=snapshot.original_url or source.canonical_url,
        canonical_url=source.canonical_url,
        provider=snapshot.provider,
        retrieved_at=retrieved_at,
        published_at=snapshot.published_at,
        extraction_status=snapshot.extraction_status,
        freshness_status="stale" if stale else "fresh",
        excerpt=snapshot.excerpt_text,
        content_sha256=snapshot.content_sha256,
        finding_ids=list(evidence),
        evidence_statuses=evidence,
    )


async def _load_research_response(
    session: AsyncSession, evaluation_id: str, query: ResearchQuery
) -> ResearchResponse:
    snapshots = list(
        (
            await session.scalars(
                select(SourceSnapshot)
                .where(SourceSnapshot.research_query_id == query.id)
                .order_by(SourceSnapshot.retrieved_at, SourceSnapshot.id)
            )
        ).all()
    )
    source_ids = {snapshot.source_id for snapshot in snapshots}
    source_map = (
        {
            item.id: item
            for item in (
                await session.scalars(select(Source).where(Source.id.in_(source_ids)))
            ).all()
        }
        if source_ids
        else {}
    )
    evidence_rows = list(
        (
            await session.scalars(
                select(ClaimEvidence)
                .join(SourceSnapshot, ClaimEvidence.snapshot_id == SourceSnapshot.id)
                .where(SourceSnapshot.research_query_id == query.id)
            )
        ).all()
    )
    evidence_map: dict[str, dict[str, str]] = {}
    for row in evidence_rows:
        evidence_map.setdefault(row.snapshot_id, {})[row.finding_id] = (
            row.support_status
        )
    return ResearchResponse(
        evaluation_id=evaluation_id,
        query_id=query.id,
        status=query.status
        if query.status in {"empty", "unavailable", "partial"}
        else "completed",
        message="This saved research request has already been processed.",
        sources=[
            _source_response(
                source_map[item.source_id], item, evidence_map.get(item.id, {})
            )
            for item in snapshots
            if item.source_id in source_map
        ],
        duplicate_count=int((query.metadata_json or {}).get("duplicate_count", 0)),
        rejected_count=int((query.metadata_json or {}).get("rejected_count", 0)),
        contradictory_evidence_visible=any(
            row.support_status == "contradicting" for row in evidence_rows
        ),
        budgets=(query.metadata_json or {}).get("budgets", {}),
    )


async def run_research(
    session: AsyncSession,
    idea_id: str,
    idempotency_key: str,
    payload: ResearchRequest,
    *,
    provider=None,
) -> ResearchResponse:
    if not idempotency_key or len(idempotency_key) > 160:
        raise HTTPException(status_code=422, detail="Invalid idempotency key")
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    fingerprint = _fingerprint(payload)
    prior_query = await session.scalar(
        select(ResearchQuery)
        .join(EvaluationSession, ResearchQuery.evaluation_id == EvaluationSession.id)
        .where(
            EvaluationSession.idea_id == idea_id,
            EvaluationSession.draft_revision == idea.draft_revision,
            ResearchQuery.idempotency_key == idempotency_key,
        )
    )
    if prior_query is not None:
        if prior_query.input_fingerprint != fingerprint:
            raise HTTPException(
                status_code=409,
                detail="Idempotency key conflicts with a different research request",
            )
        if prior_query.status in {"queued", "running"}:
            raise HTTPException(
                status_code=409, detail="Research request is already running"
            )
        return await _load_research_response(
            session, prior_query.evaluation_id, prior_query
        )

    # Keep research, its evidence, and its tool-call usage on the current
    # analysis evaluation so later improvements, scoring, and activity reads
    # see one coherent user run.
    evaluation = await session.scalar(
        select(EvaluationSession)
        .where(
            EvaluationSession.idea_id == idea_id,
            EvaluationSession.draft_revision == idea.draft_revision,
            EvaluationSession.status.in_(["completed", "incomplete"]),
        )
        .order_by(EvaluationSession.created_at.desc(), EvaluationSession.id.desc())
    )
    if evaluation is None:
        original = await session.scalar(
            select(IdeaVersion)
            .where(IdeaVersion.idea_id == idea_id)
            .order_by(IdeaVersion.version_number)
        )
        if original is None:
            raise HTTPException(status_code=409, detail="Idea has no saved version")
        evaluation = EvaluationSession(
            idea_id=idea_id,
            version_id=original.id,
            graph_thread_id=str(uuid.uuid4()),
            draft_revision=idea.draft_revision,
            idempotency_key=f"research:{hashlib.sha256(idempotency_key.encode()).hexdigest()}",
            input_fingerprint=fingerprint,
            status="researching",
            budget={},
        )
        session.add(evaluation)
        await session.flush()

    search_count = (
        await session.scalar(
            select(func.count(ResearchQuery.id))
            .join(
                EvaluationSession, ResearchQuery.evaluation_id == EvaluationSession.id
            )
            .where(
                EvaluationSession.idea_id == idea_id,
                EvaluationSession.draft_revision == idea.draft_revision,
            )
        )
        or 0
    )
    if search_count >= settings.research_max_searches_per_run:
        raise HTTPException(
            status_code=409, detail="Research search budget is exhausted"
        )
    page_count = (
        await session.scalar(
            select(func.count(SourceSnapshot.id))
            .join(ResearchQuery, SourceSnapshot.research_query_id == ResearchQuery.id)
            .join(
                EvaluationSession, ResearchQuery.evaluation_id == EvaluationSession.id
            )
            .where(
                EvaluationSession.idea_id == idea_id,
                EvaluationSession.draft_revision == idea.draft_revision,
            )
        )
        or 0
    )
    remaining_pages = settings.research_max_pages_per_run - page_count
    if remaining_pages <= 0:
        raise HTTPException(status_code=409, detail="Research page budget is exhausted")
    findings = (
        list(
            (
                await session.scalars(
                    select(Finding)
                    .join(
                        EvaluationSession, Finding.evaluation_id == EvaluationSession.id
                    )
                    .where(
                        EvaluationSession.idea_id == idea_id,
                        Finding.id.in_(payload.finding_ids),
                    )
                )
            ).all()
        )
        if payload.finding_ids
        else []
    )
    if len(findings) != len(set(payload.finding_ids)):
        raise HTTPException(
            status_code=422, detail="Finding IDs must belong to this idea"
        )

    evaluation_id = evaluation.id
    query_record = ResearchQuery(
        evaluation_id=evaluation_id,
        query_text=payload.query.strip(),
        provider="tavily",
        status="queued",
        idempotency_key=idempotency_key,
        input_fingerprint=fingerprint,
    )
    session.add(query_record)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        concurrent = await session.scalar(
            select(ResearchQuery).where(
                ResearchQuery.evaluation_id == evaluation_id,
                ResearchQuery.idempotency_key == idempotency_key,
            )
        )
        if concurrent is None or concurrent.input_fingerprint != fingerprint:
            raise HTTPException(
                status_code=409, detail="Research request conflicts"
            ) from None
        if concurrent.status in {"queued", "running"}:
            raise HTTPException(
                status_code=409, detail="Research request is already running"
            ) from None
        return await _load_research_response(
            session, concurrent.evaluation_id, concurrent
        )
    budget = RunBudget(
        max_searches=settings.research_max_searches_per_run - search_count,
        max_pages=remaining_pages,
    )
    gateway = ToolGateway(provider or TavilyAdapter())
    search_latency_ms = 0
    extraction_latency_ms: int | None = None
    search_outcome = "unavailable"
    extraction_outcome: str | None = None
    sources: list[tuple[Source, SourceSnapshot, dict[str, str]]] = []
    duplicates = 0
    rejected = 0
    extraction_failed = False
    try:
        search_started = time.monotonic()
        results = await gateway.search(payload.query, budget)
        search_latency_ms = int((time.monotonic() - search_started) * 1000)
        search_outcome = "completed"
        unique = {}
        for result in results:
            try:
                canonical = canonical_public_url(result.url)
            except ValueError:
                rejected += 1
                continue
            if canonical in unique:
                duplicates += 1
            else:
                unique[canonical] = result
        selected = list(unique.values())[: budget.max_pages]
        try:
            extraction_started = time.monotonic()
            extracts = (
                await gateway.extract(
                    [result.url for result in selected], RunBudget(1, budget.max_pages)
                )
                if selected
                else []
            )
            if selected:
                extraction_latency_ms = int(
                    (time.monotonic() - extraction_started) * 1000
                )
        except ToolUnavailable:
            extracts = []
            extraction_failed = True
            extraction_outcome = "unavailable"
        extracted_by_url = {
            canonical_public_url(page.url): page.content for page in extracts
        }
        extraction_failed = extraction_failed or len(extracted_by_url) < len(selected)
        if selected and extraction_outcome is None:
            extraction_outcome = "partial" if extraction_failed else "completed"
        now = datetime.now(UTC)
        for result in selected:
            canonical = canonical_public_url(result.url)
            extracted_text = extracted_by_url.get(canonical, "")
            text = (extracted_text or result.content)[:100000]
            status = (
                "extracted"
                if extracted_text
                else "failed"
                if extraction_failed
                else "unavailable"
            )
            if not text:
                text = "No extractable public text was returned by the provider."
            source = await session.scalar(
                select(Source).where(Source.canonical_url == canonical)
            )
            if source is None:
                source = Source(
                    canonical_url=canonical,
                    title=result.title or None,
                    domain=urlsplit(canonical).hostname,
                    metadata_json={"provider": "tavily"},
                )
                session.add(source)
                await session.flush()
            snapshot = SourceSnapshot(
                source_id=source.id,
                research_query_id=query_record.id,
                original_url=result.url,
                title=result.title or None,
                provider="tavily",
                published_at=result.published_at,
                extraction_status=status,
                retrieved_at=now,
                excerpt_text=text,
                content_sha256=hashlib.sha256(text.encode()).hexdigest(),
                stale_after=now + timedelta(days=30),
            )
            session.add(snapshot)
            await session.flush()
            statuses = {}
            for finding in findings:
                finding_text = f"{finding.title}. {finding.explanation}"
                evidence_status = _evidence_status(finding_text, text)
                if evidence_status:
                    statuses[finding.id] = evidence_status
                    session.add(
                        ClaimEvidence(
                            finding_id=finding.id,
                            snapshot_id=snapshot.id,
                            excerpt=text[:4000],
                            support_status=evidence_status,
                        )
                    )
            sources.append((source, snapshot, statuses))
        query_record.status = (
            "partial"
            if (extraction_failed or rejected) and (sources or rejected)
            else "completed"
            if sources
            else "empty"
        )
        message = (
            "Some provider results were unavailable or rejected as unsafe; saved sources need review."
            if query_record.status == "partial"
            else "Sources were saved for review."
            if sources
            else "Not found in this search; this does not establish that no sources exist."
        )
    except ToolUnavailable:
        query_record.status = "unavailable"
        message = "The search provider is unavailable or not configured. No sources were verified."

    contradiction = any(
        status == "contradicting"
        for _, _, mapping in sources
        for status in mapping.values()
    )
    outcome = query_record.status
    remaining_searches = max(
        0, settings.research_max_searches_per_run - search_count - 1
    )
    query_record.metadata_json = {
        "duplicate_count": duplicates,
        "rejected_count": rejected,
        "budgets": {
            "searches_remaining": remaining_searches,
            "pages_used": page_count + len(sources),
            "pages_limit": settings.research_max_pages_per_run,
        },
    }
    session.add(
        ToolCall(
            evaluation_id=evaluation.id,
            tool_name="tavily.search",
            outcome=search_outcome,
            latency_ms=search_latency_ms,
            limits={
                "max_searches": budget.max_searches,
                "max_results": budget.max_pages,
            },
        )
    )
    if extraction_outcome is not None:
        session.add(
            ToolCall(
                evaluation_id=evaluation.id,
                tool_name="tavily.extract",
                outcome=extraction_outcome,
                latency_ms=extraction_latency_ms,
                limits={"max_pages": budget.max_pages, "actual_pages": len(sources)},
            )
        )
    await session.commit()
    return ResearchResponse(
        evaluation_id=evaluation.id,
        query_id=query_record.id,
        status=outcome
        if outcome in {"empty", "unavailable", "partial"}
        else "completed",
        message=message,
        sources=[
            _source_response(source, snapshot, mapping)
            for source, snapshot, mapping in sources
        ],
        duplicate_count=duplicates,
        rejected_count=rejected,
        contradictory_evidence_visible=contradiction,
        budgets=query_record.metadata_json["budgets"],
    )


async def get_latest_research(session: AsyncSession, idea_id: str) -> ResearchResponse:
    if await session.get(Idea, idea_id) is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    query = await session.scalar(
        select(ResearchQuery)
        .join(EvaluationSession, ResearchQuery.evaluation_id == EvaluationSession.id)
        .where(EvaluationSession.idea_id == idea_id)
        .order_by(ResearchQuery.created_at.desc(), ResearchQuery.id.desc())
    )
    if query is None:
        raise HTTPException(status_code=404, detail="No research has been saved")
    return await _load_research_response(session, query.evaluation_id, query)
