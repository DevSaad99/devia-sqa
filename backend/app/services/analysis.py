"""Draft analysis through the centralized model usage manager."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models.domain import (
    EvaluationEvent,
    EvaluationSession,
    Finding,
    Idea,
    IdeaVersion,
)
from app.db.models.domain import (
    IdeaContext as IdeaContextRecord,
)
from app.models.contracts import (
    Capability,
    MessageRole,
    ModelMessage,
    ModelRequest,
)
from app.models.registry import EligibleTask
from app.models.router import RouteStatus
from app.schemas.analysis import (
    AnalysisFindingResponse,
    AnalysisGeneration,
    AnalysisResponse,
    GeneratedFinding,
)
from app.schemas.clarifications import ContextField
from app.schemas.ideas import IdeaContext
from app.services.model_runtime import build_llm_usage_manager

_CONTEXT_LABELS: tuple[tuple[ContextField, str], ...] = (
    ("customer", "Target customer or user"),
    ("region", "City, region, or country"),
    ("budget", "Budget or available resources"),
    ("goal", "Goal or intended outcome"),
    ("stage", "Current stage"),
    ("skills_resources", "Available skills and resources"),
    ("constraints", "Constraints"),
)

_SYSTEM_PROMPT = """Assess the submitted idea using only the user-provided information in the user message.
Return concise structured strengths, concerns, risks, and assumptions that are relevant to this idea.
Do not invent user details, market facts, competitor facts, citations, or source IDs. No external research has run.
If information is insufficient, return fewer findings, set incomplete to true, and explain the limitation.
Separate impact from confidence. Do not reveal private reasoning; return only the requested findings and brief explanations."""


def _canonical(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _fingerprint(snapshot: dict[str, object]) -> str:
    return hashlib.sha256(_canonical(snapshot).encode("utf-8")).hexdigest()


def _model_input(snapshot: dict[str, object]) -> str:
    return _canonical({"basis": "user_provided", "idea": snapshot})


def _idea_snapshot(idea: Idea, context: IdeaContext) -> dict[str, object]:
    return {
        "title": idea.title,
        "idea_type": idea.idea_type,
        "description": (idea.current_draft or {}).get("description", ""),
        "context": context.model_dump(mode="json"),
    }


def _information_char_count(snapshot: dict[str, object]) -> int:
    context = snapshot.get("context", {})
    if not isinstance(context, dict):
        context = {}
    parts = [str(snapshot.get("title", "")), str(snapshot.get("description", ""))]
    idea_type = snapshot.get("idea_type")
    if idea_type:
        parts.append(str(idea_type))
    for field in context.values():
        if not isinstance(field, dict) or field.get("certainty") != "known":
            continue
        parts.extend(
            str(value)
            for value in field.values()
            if value is not None and value != "known"
        )
    return sum(len(part.strip()) for part in parts)


def _context_gaps(context: IdeaContext, fingerprint: str) -> list[Finding]:
    findings: list[Finding] = []
    for field_key, label in _CONTEXT_LABELS:
        field = getattr(context, field_key)
        if field.certainty == "known":
            continue
        state = "not sure yet" if field.certainty == "not_sure" else "not provided"
        findings.append(
            Finding(
                finding_type="missing_information",
                title=f"{label} is {state}",
                explanation=f"The saved idea context says this field is {state}.",
                confidence=1.0,
                impact="medium",
                provenance={
                    "basis": "user_provided",
                    "context_field": field_key,
                    "certainty": field.certainty,
                    "input_fingerprint": fingerprint,
                    "why_it_matters": f"{label} can change which next steps fit this idea.",
                    "source_ids": [],
                },
                status="open",
            )
        )
    return findings


def _generated_finding(
    item: GeneratedFinding,
    *,
    evaluation_id: str,
    fingerprint: str,
    provider_id: str,
    model_id: str,
) -> Finding:
    basis = "assumption" if item.finding_type == "assumption" else "ai_assessment"
    return Finding(
        evaluation_id=evaluation_id,
        finding_type=item.finding_type,
        title=item.title.strip(),
        explanation=item.explanation.strip(),
        confidence=item.confidence,
        impact=item.impact,
        provenance={
            "basis": basis,
            "provider_id": provider_id,
            "model_id": model_id,
            "input_fingerprint": fingerprint,
            "why_it_matters": item.why_it_matters.strip(),
            "source_ids": [],
        },
        status="open",
    )


async def run_analysis(
    session: AsyncSession,
    idea_id: str,
    idempotency_key: str,
) -> AnalysisResponse:
    if not idempotency_key or len(idempotency_key) > 160:
        raise HTTPException(status_code=422, detail="Invalid idempotency key")
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    context_record = await session.get(IdeaContextRecord, idea_id)
    context = IdeaContext.model_validate(
        context_record.fields_json if context_record else {}
    )
    snapshot = _idea_snapshot(idea, context)
    fingerprint = _fingerprint(snapshot)
    draft_revision = idea.draft_revision

    existing = await session.scalar(
        select(EvaluationSession).where(
            EvaluationSession.idea_id == idea_id,
            EvaluationSession.draft_revision == draft_revision,
            EvaluationSession.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.input_fingerprint != fingerprint:
            raise HTTPException(status_code=409, detail="Analysis input changed")
        if existing.status == "running":
            raise HTTPException(status_code=409, detail="Analysis is already running")
        if existing.status not in {"queued", "waiting_for_clarification"}:
            return await _load_response(session, existing)
        evaluation = existing
    else:
        evaluation = None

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
            draft_revision=draft_revision,
            idempotency_key=idempotency_key,
            input_fingerprint=fingerprint,
            status="running",
            budget={},
        )
        session.add(evaluation)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            concurrent = await session.scalar(
                select(EvaluationSession).where(
                    EvaluationSession.idea_id == idea_id,
                    EvaluationSession.draft_revision == draft_revision,
                    EvaluationSession.idempotency_key == idempotency_key,
                )
            )
            if concurrent is None or concurrent.input_fingerprint != fingerprint:
                raise HTTPException(
                    status_code=409, detail="Analysis request conflicts"
                ) from None
            if concurrent.status == "running":
                raise HTTPException(
                    status_code=409, detail="Analysis is already running"
                ) from None
            return await _load_response(session, concurrent)
    evaluation_id = evaluation.id

    low_information = _information_char_count(snapshot) < 60
    if low_information:
        limitations = [
            "The saved description and known context are too limited for a useful analysis.",
            "Add more user-provided detail and start a new analysis.",
            "No external research has run; market and competitor claims are not verified.",
        ]
        for finding in _context_gaps(context, fingerprint):
            finding.evaluation_id = evaluation_id
            session.add(finding)
        evaluation.status = "incomplete"
        await _record_event(
            session,
            evaluation_id,
            "analysis-incomplete",
            "analysis_incomplete",
            {"reason": "low_information", "limitations": limitations},
        )
        await session.commit()
        await session.refresh(evaluation)
        return await _load_response(session, evaluation)

    await session.commit()
    session_factory = async_sessionmaker(bind=session.bind, expire_on_commit=False)
    try:
        manager = build_llm_usage_manager(session_factory)
    except (TypeError, ValueError):
        limitations = [
            "Model settings are invalid. Review model settings, then start a new analysis.",
            "No external research has run; market and competitor claims are not verified.",
        ]
        for finding in _context_gaps(context, fingerprint):
            finding.evaluation_id = evaluation_id
            session.add(finding)
        evaluation.status = "waiting_for_provider"
        await _record_event(
            session,
            evaluation_id,
            "analysis-invalid-model-settings",
            "analysis_waiting_for_provider",
            {"pause_reason": "invalid_model_settings", "limitations": limitations},
        )
        await session.commit()
        await session.refresh(evaluation)
        return await _load_response(session, evaluation)
    request = ModelRequest(
        messages=[
            ModelMessage(role=MessageRole.SYSTEM, content=_SYSTEM_PROMPT),
            ModelMessage(role=MessageRole.USER, content=_model_input(snapshot)),
        ],
        required_capabilities=frozenset({Capability.CHAT, Capability.JSON_SCHEMA}),
        output_model=AnalysisGeneration,
        max_output_tokens=1800,
        temperature=0.2,
    )
    try:
        result = await manager.execute(
            EligibleTask.ANALYSIS,
            request,
            session_key=evaluation_id,
            idempotency_key=idempotency_key,
            prompt_version="idea-analysis-v1",
            schema_version="analysis-generation-v1",
        )
    except Exception:  # noqa: BLE001 — provider and storage errors stay out of API responses.
        limitations = [
            "The analysis service could not complete this run. Review model settings and start a new analysis.",
            "No external research has run; market and competitor claims are not verified.",
        ]
        for finding in _context_gaps(context, fingerprint):
            finding.evaluation_id = evaluation_id
            session.add(finding)
        evaluation.status = "failed"
        await _record_event(
            session,
            evaluation_id,
            "analysis-failed",
            "analysis_failed",
            {"reason": "model_operation_failed", "limitations": limitations},
        )
        await session.commit()
        raise HTTPException(
            status_code=503,
            detail="Analysis could not be completed. Review activity and try again.",
        ) from None
    outcome = result.outcome
    if outcome.status != RouteStatus.COMPLETED or outcome.response is None:
        limitations = [
            "No configured model completed the analysis. Check model settings, then start a new analysis.",
            "No external research has run; market and competitor claims are not verified.",
        ]
        for finding in _context_gaps(context, fingerprint):
            finding.evaluation_id = evaluation_id
            session.add(finding)
        evaluation.status = "waiting_for_provider"
        await _record_event(
            session,
            evaluation_id,
            "analysis-waiting-for-provider",
            "analysis_waiting_for_provider",
            {
                "pause_reason": outcome.pause_reason.value
                if outcome.pause_reason
                else "provider_unavailable",
                "attempt_count": len(outcome.attempts),
                "limitations": limitations,
            },
        )
        await session.commit()
        await session.refresh(evaluation)
        return await _load_response(session, evaluation)

    generated = outcome.response.structured_output
    if not isinstance(generated, AnalysisGeneration):
        limitations = [
            "The model returned no validated analysis. Review model settings and start a new analysis.",
            "No external research has run; market and competitor claims are not verified.",
        ]
        for finding in _context_gaps(context, fingerprint):
            finding.evaluation_id = evaluation_id
            session.add(finding)
        evaluation.status = "failed"
        await _record_event(
            session,
            evaluation_id,
            "analysis-invalid-output",
            "analysis_failed",
            {"reason": "validated_output_missing", "limitations": limitations},
        )
        await session.commit()
        raise HTTPException(
            status_code=503, detail="Model returned no validated analysis"
        )

    for item in generated.findings:
        session.add(
            _generated_finding(
                item,
                evaluation_id=evaluation_id,
                fingerprint=fingerprint,
                provider_id=outcome.response.provider_id,
                model_id=outcome.response.model_id,
            )
        )
    for finding in _context_gaps(context, fingerprint):
        finding.evaluation_id = evaluation_id
        session.add(finding)

    limitations = list(generated.limitations)
    if any(getattr(context, key).certainty != "known" for key, _ in _CONTEXT_LABELS):
        limitations.append("Some context fields are unset or marked not sure.")
    limitations.append(
        "No external research has run; market and competitor claims are not verified."
    )
    incomplete = generated.incomplete or any(
        getattr(context, key).certainty != "known" for key, _ in _CONTEXT_LABELS
    )
    evaluation.status = "incomplete" if incomplete else "completed"
    await _record_event(
        session,
        evaluation_id,
        "analysis-finished",
        "analysis_incomplete" if incomplete else "analysis_completed",
        {
            "assessment_incomplete": incomplete,
            "provider_id": outcome.response.provider_id,
            "model_id": outcome.response.model_id,
            "limitations": limitations,
            "input_fingerprint": fingerprint,
        },
    )
    await session.commit()
    await session.refresh(evaluation)
    return await _load_response(session, evaluation)


async def _record_event(
    session: AsyncSession,
    evaluation_id: str,
    event_key: str,
    event_type: str,
    summary: dict[str, Any],
) -> None:
    event_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"devia:{evaluation_id}:{event_key}"))
    if await session.get(EvaluationEvent, event_id) is not None:
        return
    latest = await session.scalar(
        select(func.max(EvaluationEvent.sequence_number)).where(
            EvaluationEvent.evaluation_id == evaluation_id
        )
    )
    session.add(
        EvaluationEvent(
            id=event_id,
            evaluation_id=evaluation_id,
            sequence_number=int(latest or 0) + 1,
            event_type=event_type,
            summary=summary,
        )
    )


async def _load_response(
    session: AsyncSession, evaluation: EvaluationSession
) -> AnalysisResponse:
    findings = list(
        (
            await session.scalars(
                select(Finding)
                .where(Finding.evaluation_id == evaluation.id)
                .order_by(Finding.created_at, Finding.id)
            )
        ).all()
    )
    event = await session.scalar(
        select(EvaluationEvent)
        .where(EvaluationEvent.evaluation_id == evaluation.id)
        .order_by(EvaluationEvent.sequence_number.desc())
        .limit(1)
    )
    summary = event.summary if event is not None else {}
    limitations = summary.get("limitations", [])
    assessment_incomplete = evaluation.status != "completed" or bool(
        summary.get("assessment_incomplete", evaluation.status != "completed")
    )
    return AnalysisResponse(
        evaluation_id=evaluation.id,
        idea_id=evaluation.idea_id,
        draft_revision=evaluation.draft_revision or 1,
        status=evaluation.status,
        assessment_incomplete=assessment_incomplete,
        input_fingerprint=evaluation.input_fingerprint or "",
        findings=[
            AnalysisFindingResponse(
                id=finding.id,
                finding_type=finding.finding_type,
                title=finding.title,
                explanation=finding.explanation,
                why_it_matters=str(finding.provenance.get("why_it_matters", "")),
                confidence=finding.confidence,
                impact=finding.impact or "unknown",
                basis=finding.provenance.get("basis", "user_provided"),
                source_ids=list(finding.provenance.get("source_ids", [])),
                status=finding.status,
                provenance=finding.provenance,
            )
            for finding in findings
        ],
        limitations=[str(item) for item in limitations],
        provider_id=summary.get("provider_id"),
        model_id=summary.get("model_id"),
    )


async def get_latest_analysis(session: AsyncSession, idea_id: str) -> AnalysisResponse:
    if await session.get(Idea, idea_id) is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    evaluation = await session.scalar(
        select(EvaluationSession)
        .where(
            EvaluationSession.idea_id == idea_id,
            EvaluationSession.draft_revision.is_not(None),
        )
        .order_by(EvaluationSession.created_at.desc(), EvaluationSession.id.desc())
    )
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return await _load_response(session, evaluation)
