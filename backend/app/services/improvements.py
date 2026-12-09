"""Generate concern-linked changes and confirm explicit revision drafts."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.base import utc_now
from app.db.models.domain import (
    ClaimEvidence,
    EvaluationSession,
    Finding,
    Idea,
    IdeaVersion,
    Improvement,
    ImprovementBatch,
    ImprovementDecision,
    RevisionDraft,
)
from app.db.models.domain import (
    IdeaContext as IdeaContextRecord,
)
from app.models.contracts import Capability, MessageRole, ModelMessage, ModelRequest
from app.models.registry import EligibleTask
from app.models.router import RouteStatus
from app.schemas.ideas import IdeaContext
from app.schemas.improvements import (
    ConfirmedRevisionResponse,
    ImprovementBatchResponse,
    ImprovementDecisionInput,
    ImprovementDecisionRecord,
    ImprovementGeneration,
    ImprovementRecord,
    RevisionChange,
    RevisionDraftRecord,
    RevisionDraftRequest,
)
from app.services.model_runtime import build_llm_usage_manager

_SYSTEM_PROMPT = """Suggest practical changes to the idea using only the supplied draft, findings, and evidence references.
Every suggestion must address at least one supplied finding ID. Return only those exact finding IDs and evidence IDs supplied in the input. Do not invent market facts, citations, budgets, or research. Keep the proposed change distinct from its expected effect, trade-offs, assumptions, and optional effort estimate. Label estimates as estimates. Do not reveal private reasoning."""


def _hash(value: object) -> str:
    canonical = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _current_evaluation(session: AsyncSession, idea: Idea) -> EvaluationSession:
    evaluation = await session.scalar(
        select(EvaluationSession)
        .where(
            EvaluationSession.idea_id == idea.id,
            EvaluationSession.draft_revision == idea.draft_revision,
            EvaluationSession.status.in_(["completed", "incomplete"]),
        )
        .order_by(EvaluationSession.created_at.desc(), EvaluationSession.id.desc())
    )
    if evaluation is None:
        raise HTTPException(
            status_code=409,
            detail="Run an analysis on the current draft before generating improvements",
        )
    return evaluation


async def _batch_response(
    session: AsyncSession, batch: ImprovementBatch
) -> ImprovementBatchResponse:
    improvements = list(
        (
            await session.scalars(
                select(Improvement)
                .where(Improvement.batch_id == batch.id)
                .order_by(Improvement.created_at, Improvement.id)
            )
        ).all()
    )
    decisions = (
        list(
            (
                await session.scalars(
                    select(ImprovementDecision).where(
                        ImprovementDecision.improvement_id.in_(
                            [item.id for item in improvements]
                        )
                    )
                )
            ).all()
        )
        if improvements
        else []
    )
    decision_by_improvement = {item.improvement_id: item for item in decisions}
    return ImprovementBatchResponse(
        id=batch.id,
        evaluation_id=batch.evaluation_id,
        status=batch.status,
        limitation=batch.limitation,
        provider_id=batch.provider_id,
        model_id=batch.model_id,
        improvements=[
            ImprovementRecord(
                id=item.id,
                finding_id=item.finding_id,
                related_finding_ids=item.related_finding_ids or [item.finding_id],
                title=item.title,
                proposed_change=item.description,
                expected_effect=item.expected_effect,
                effort_estimate=item.effort_estimate,
                tradeoffs=item.tradeoffs or [],
                assumptions=item.assumptions or [],
                evidence_refs=item.evidence_refs or [],
                provenance=item.provenance or {},
                decision=(
                    ImprovementDecisionRecord.model_validate(
                        decision_by_improvement[item.id], from_attributes=True
                    )
                    if item.id in decision_by_improvement
                    else None
                ),
            )
            for item in improvements
        ],
    )


async def get_improvements(
    session: AsyncSession, idea_id: str
) -> ImprovementBatchResponse:
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    workflow_evaluations = list(
        (
            await session.scalars(
                select(EvaluationSession)
                .where(
                    EvaluationSession.idea_id == idea_id,
                    EvaluationSession.draft_revision == idea.draft_revision,
                )
                .order_by(
                    EvaluationSession.created_at.desc(), EvaluationSession.id.desc()
                )
            )
        ).all()
    )
    for evaluation in workflow_evaluations:
        if (evaluation.budget or {}).get("workflow_mode") != "evaluation":
            continue
        batch = await session.scalar(
            select(ImprovementBatch)
            .where(ImprovementBatch.evaluation_id == evaluation.id)
            .order_by(ImprovementBatch.created_at.desc(), ImprovementBatch.id.desc())
        )
        if batch is not None:
            return await _batch_response(session, batch)
        raise HTTPException(
            status_code=404, detail="No improvement suggestions are saved"
        )

    evaluation = await _current_evaluation(session, idea)
    batch = await session.scalar(
        select(ImprovementBatch)
        .where(ImprovementBatch.evaluation_id == evaluation.id)
        .order_by(ImprovementBatch.created_at.desc(), ImprovementBatch.id.desc())
    )
    if batch is None:
        raise HTTPException(
            status_code=404, detail="No improvement suggestions are saved"
        )
    return await _batch_response(session, batch)


async def generate_improvements(
    session: AsyncSession,
    idea_id: str,
    idempotency_key: str,
    *,
    count: int = 6,
) -> ImprovementBatchResponse:
    if not idempotency_key or len(idempotency_key) > 160:
        raise HTTPException(status_code=422, detail="Invalid idempotency key")
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    evaluation = await _current_evaluation(session, idea)
    findings = list(
        (
            await session.scalars(
                select(Finding)
                .where(
                    Finding.evaluation_id == evaluation.id,
                    Finding.status.in_(["open", "discussed", "unresolved"]),
                    Finding.finding_type.in_(["concern", "risk", "strength"]),
                )
                .order_by(Finding.created_at, Finding.id)
            )
        ).all()
    )
    context = await session.get(IdeaContextRecord, idea_id)
    input_data = {
        "idea": {
            "title": idea.title,
            "idea_type": idea.idea_type,
            "description": (idea.current_draft or {}).get("description", ""),
            "context": IdeaContext.model_validate(
                context.fields_json if context else {}
            ).model_dump(mode="json"),
        },
        "findings": [
            {
                "id": item.id,
                "type": item.finding_type,
                "title": item.title,
                "explanation": item.explanation,
                "why_it_matters": item.provenance.get("why_it_matters", ""),
                "basis": item.provenance.get("basis", "unknown"),
                "source_ids": item.provenance.get("source_ids", []),
            }
            for item in findings
        ],
        "max_suggestions": count,
    }
    fingerprint = _hash(input_data)
    existing = await session.scalar(
        select(ImprovementBatch).where(
            ImprovementBatch.evaluation_id == evaluation.id,
            ImprovementBatch.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.input_fingerprint != fingerprint:
            raise HTTPException(
                status_code=409,
                detail="Improvement request key conflicts with saved input",
            )
        if existing.status == "running":
            raise HTTPException(
                status_code=409, detail="Improvement generation is already running"
            )
        return await _batch_response(session, existing)

    batch = ImprovementBatch(
        evaluation_id=evaluation.id,
        idempotency_key=idempotency_key,
        input_fingerprint=fingerprint,
        status="running",
    )
    session.add(batch)
    await session.flush()
    if not findings:
        batch.status = "completed"
        batch.limitation = "No open concern, risk, or opportunity was available for improvement suggestions."
        await session.commit()
        return await _batch_response(session, batch)
    await session.commit()

    try:
        factory = async_sessionmaker(bind=session.bind, expire_on_commit=False)
        manager = build_llm_usage_manager(factory)
        request = ModelRequest(
            messages=[
                ModelMessage(role=MessageRole.SYSTEM, content=_SYSTEM_PROMPT),
                ModelMessage(
                    role=MessageRole.USER,
                    content=json.dumps(input_data, ensure_ascii=False, sort_keys=True),
                ),
            ],
            required_capabilities=frozenset({Capability.CHAT, Capability.JSON_SCHEMA}),
            output_model=ImprovementGeneration,
            max_output_tokens=3_000,
            temperature=0.25,
        )
        result = await manager.execute(
            EligibleTask.IMPROVEMENTS,
            request,
            session_key=evaluation.id,
            idempotency_key=f"improvements:{idempotency_key}",
            prompt_version="improvements-v1",
            schema_version="improvement-generation-v1",
        )
    except Exception:  # noqa: BLE001 — provider/runtime details are intentionally not exposed.
        batch.status = "failed"
        batch.limitation = "Improvement suggestions could not be generated. Review model settings and try a new request."
        await session.commit()
        return await _batch_response(session, batch)

    outcome = result.outcome
    if outcome.status != RouteStatus.COMPLETED or outcome.response is None:
        batch.status = "waiting_for_provider"
        batch.limitation = "No configured model completed this operation. Check model settings, then try a new request."
        await session.commit()
        return await _batch_response(session, batch)
    generated = outcome.response.structured_output
    if not isinstance(generated, ImprovementGeneration):
        batch.status = "failed"
        batch.limitation = "The model returned no validated suggestions. Try again with a compatible model."
        await session.commit()
        return await _batch_response(session, batch)

    finding_by_id = {item.id: item for item in findings}
    claim_rows = list(
        (
            await session.scalars(
                select(ClaimEvidence).where(
                    ClaimEvidence.finding_id.in_(list(finding_by_id))
                )
            )
        ).all()
    )
    evidence_by_finding: dict[str, set[str]] = {}
    for claim in claim_rows:
        evidence_by_finding.setdefault(claim.finding_id, set()).add(claim.snapshot_id)
    for item in generated.improvements[:count]:
        if not item.finding_ids or not set(item.finding_ids).issubset(finding_by_id):
            batch.status = "failed"
            batch.limitation = "The model returned a suggestion outside the current findings. No suggestions were saved."
            await session.commit()
            return await _batch_response(session, batch)
        permitted_refs = set().union(
            *(evidence_by_finding.get(fid, set()) for fid in item.finding_ids)
        )
        if not set(item.evidence_refs).issubset(permitted_refs):
            batch.status = "failed"
            batch.limitation = "The model returned an unknown evidence reference. No suggestions were saved."
            await session.commit()
            return await _batch_response(session, batch)
        primary_finding = item.finding_ids[0]
        session.add(
            Improvement(
                evaluation_id=evaluation.id,
                finding_id=primary_finding,
                batch_id=batch.id,
                title=item.title,
                description=item.proposed_change,
                expected_effect=item.expected_effect,
                effort_estimate=item.effort_estimate,
                tradeoffs=item.tradeoffs,
                assumptions=item.assumptions,
                evidence_refs=item.evidence_refs,
                related_finding_ids=item.finding_ids,
                provenance={
                    "basis": "ai_assessment",
                    "provider_id": outcome.response.provider_id,
                    "model_id": outcome.response.model_id,
                    "input_fingerprint": fingerprint,
                },
            )
        )
    batch.status = "completed"
    batch.provider_id = outcome.response.provider_id
    batch.model_id = outcome.response.model_id
    batch.limitation = " ".join(generated.limitations) or None
    await session.commit()
    return await _batch_response(session, batch)


async def save_improvement_decision(
    session: AsyncSession,
    improvement_id: str,
    payload: ImprovementDecisionInput,
) -> ImprovementRecord:
    improvement = await session.get(Improvement, improvement_id)
    if improvement is None:
        raise HTTPException(status_code=404, detail="Improvement not found")
    current = await session.scalar(
        select(ImprovementDecision).where(
            ImprovementDecision.improvement_id == improvement_id
        )
    )
    if current is None:
        if payload.expected_revision != 0:
            raise HTTPException(
                status_code=409,
                detail="Improvement decision changed. Reload before editing.",
            )
        current = ImprovementDecision(
            improvement_id=improvement_id,
            decision=payload.decision,
            edited_text=payload.edited_text.strip() if payload.edited_text else None,
            rationale=payload.rationale.strip() if payload.rationale else None,
            revision_number=1,
        )
        session.add(current)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            current = await session.scalar(
                select(ImprovementDecision).where(
                    ImprovementDecision.improvement_id == improvement_id
                )
            )
            if current is None:
                raise HTTPException(
                    status_code=409, detail="Improvement decision conflicted"
                ) from None
    else:
        desired_edit = payload.edited_text.strip() if payload.edited_text else None
        desired_rationale = payload.rationale.strip() if payload.rationale else None
        if (
            payload.expected_revision < current.revision_number
            and current.decision == payload.decision
            and current.edited_text == desired_edit
            and current.rationale == desired_rationale
        ):
            pass
        elif payload.expected_revision != current.revision_number:
            raise HTTPException(
                status_code=409,
                detail="Improvement decision changed. Reload before editing.",
            )
        else:
            result = await session.execute(
                update(ImprovementDecision)
                .where(
                    ImprovementDecision.id == current.id,
                    ImprovementDecision.revision_number == payload.expected_revision,
                )
                .values(
                    decision=payload.decision,
                    edited_text=desired_edit,
                    rationale=desired_rationale,
                    revision_number=ImprovementDecision.revision_number + 1,
                    decided_at=utc_now(),
                    updated_at=utc_now(),
                )
            )
            if result.rowcount != 1:
                await session.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Improvement decision changed. Reload before editing.",
                )
            await session.refresh(current)
    if current is None:
        raise HTTPException(status_code=409, detail="Improvement decision conflicted")
    decision = ImprovementDecisionRecord.model_validate(current, from_attributes=True)
    return ImprovementRecord(
        id=improvement.id,
        finding_id=improvement.finding_id,
        related_finding_ids=improvement.related_finding_ids or [improvement.finding_id],
        title=improvement.title,
        proposed_change=improvement.description,
        expected_effect=improvement.expected_effect,
        effort_estimate=improvement.effort_estimate,
        tradeoffs=improvement.tradeoffs or [],
        assumptions=improvement.assumptions or [],
        evidence_refs=improvement.evidence_refs or [],
        provenance=improvement.provenance or {},
        decision=decision,
    )


async def _latest_base_version(session: AsyncSession, idea_id: str) -> IdeaVersion:
    version = await session.scalar(
        select(IdeaVersion)
        .where(IdeaVersion.idea_id == idea_id)
        .order_by(IdeaVersion.version_number.desc())
    )
    if version is None:
        raise HTTPException(status_code=409, detail="Idea has no saved version")
    return version


async def _revision_response(
    session: AsyncSession, revision: RevisionDraft
) -> RevisionDraftRecord:
    base = await session.get(IdeaVersion, revision.base_version_id)
    if base is None:
        raise HTTPException(status_code=409, detail="Revision base version is missing")
    selected = revision.snapshot.get("selected_changes", [])
    before = revision.snapshot.get("before", {})
    after = revision.snapshot.get("after", {})
    return RevisionDraftRecord(
        id=revision.id,
        status=revision.status,
        base_version_id=revision.base_version_id,
        base_version_number=base.version_number,
        selected_decision_ids=revision.selected_decision_ids,
        changes=[RevisionChange.model_validate(item) for item in selected],
        before=before,
        after=after,
        revision_number=revision.revision_number,
        confirmed_version_id=revision.confirmed_version_id,
    )


async def create_revision_draft(
    session: AsyncSession,
    idea_id: str,
    idempotency_key: str,
    payload: RevisionDraftRequest,
) -> RevisionDraftRecord:
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    request_fingerprint = _hash(payload.model_dump(mode="json"))
    existing = await session.scalar(
        select(RevisionDraft).where(
            RevisionDraft.idea_id == idea_id,
            RevisionDraft.idempotency_key == idempotency_key,
        )
    )
    if existing is not None:
        if existing.request_fingerprint != request_fingerprint:
            raise HTTPException(
                status_code=409,
                detail="Revision request key conflicts with saved selection",
            )
        return await _revision_response(session, existing)

    base = await _latest_base_version(session, idea_id)
    if base.id != payload.base_version_id:
        raise HTTPException(
            status_code=409, detail="The selected base version is no longer current"
        )
    evaluation = await _current_evaluation(session, idea)
    decision_rows = list(
        (
            await session.execute(
                select(ImprovementDecision, Improvement)
                .join(Improvement, Improvement.id == ImprovementDecision.improvement_id)
                .where(
                    ImprovementDecision.id.in_(payload.decision_ids),
                    Improvement.evaluation_id == evaluation.id,
                )
            )
        ).all()
    )
    by_id = {
        decision.id: (decision, improvement) for decision, improvement in decision_rows
    }
    if set(by_id) != set(payload.decision_ids):
        raise HTTPException(
            status_code=422,
            detail="Every selected decision must belong to the current analysis",
        )
    selected_changes = []
    for decision_id in payload.decision_ids:
        decision, improvement = by_id[decision_id]
        if decision.decision not in {"accepted", "edited"}:
            raise HTTPException(
                status_code=422, detail="Rejected suggestions cannot enter a revision"
            )
        selected_changes.append(
            {
                "improvement_id": improvement.id,
                "decision_id": decision.id,
                "finding_ids": improvement.related_finding_ids
                or [improvement.finding_id],
                "title": improvement.title,
                "proposed_change": decision.edited_text
                if decision.decision == "edited"
                else improvement.description,
                "expected_effect": improvement.expected_effect,
                "effort_estimate": improvement.effort_estimate,
                "tradeoffs": improvement.tradeoffs or [],
                "assumptions": improvement.assumptions or [],
                "evidence_refs": improvement.evidence_refs or [],
                "decision": decision.decision,
            }
        )

    context = await session.get(IdeaContextRecord, idea_id)
    before = {
        "title": idea.title,
        "idea_type": idea.idea_type,
        "description": (idea.current_draft or {}).get("description", ""),
        "context": IdeaContext.model_validate(
            context.fields_json if context else {}
        ).model_dump(mode="json"),
    }
    applied = "\n".join(
        f"- {item['title']}: {item['proposed_change']}" for item in selected_changes
    )
    after = {
        **before,
        "description": f"{before['description'].rstrip()}\n\nPlanned improvements:\n{applied}",
    }
    revision = RevisionDraft(
        idea_id=idea_id,
        base_version_id=base.id,
        selected_decision_ids=payload.decision_ids,
        snapshot={
            "before": before,
            "after": after,
            "selected_changes": selected_changes,
        },
        status="draft",
        idempotency_key=idempotency_key,
        request_fingerprint=request_fingerprint,
    )
    session.add(revision)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        replay = await session.scalar(
            select(RevisionDraft).where(
                RevisionDraft.idea_id == idea_id,
                RevisionDraft.idempotency_key == idempotency_key,
            )
        )
        if replay is not None and replay.request_fingerprint == request_fingerprint:
            return await _revision_response(session, replay)
        raise HTTPException(
            status_code=409, detail="Revision draft conflicted"
        ) from None
    await session.refresh(revision)
    return await _revision_response(session, revision)


async def get_revision_draft(
    session: AsyncSession, revision_id: str
) -> RevisionDraftRecord:
    revision = await session.get(RevisionDraft, revision_id)
    if revision is None:
        raise HTTPException(status_code=404, detail="Revision draft not found")
    return await _revision_response(session, revision)


async def get_latest_revision_draft(
    session: AsyncSession, idea_id: str
) -> RevisionDraftRecord:
    if await session.get(Idea, idea_id) is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    revision = await session.scalar(
        select(RevisionDraft)
        .where(RevisionDraft.idea_id == idea_id)
        .order_by(RevisionDraft.updated_at.desc(), RevisionDraft.id.desc())
    )
    if revision is None:
        raise HTTPException(status_code=404, detail="No revision draft is saved")
    return await _revision_response(session, revision)


async def confirm_revision_draft(
    session: AsyncSession, revision_id: str, idempotency_key: str
) -> ConfirmedRevisionResponse:
    if not idempotency_key or len(idempotency_key) > 160:
        raise HTTPException(status_code=422, detail="Invalid idempotency key")
    revision = await session.get(RevisionDraft, revision_id)
    if revision is None:
        raise HTTPException(status_code=404, detail="Revision draft not found")
    if revision.status == "confirmed" and revision.confirmed_version_id:
        version = await session.get(IdeaVersion, revision.confirmed_version_id)
        if version is not None:
            return ConfirmedRevisionResponse(
                draft=await _revision_response(session, revision),
                confirmed_version_id=version.id,
                version_number=version.version_number,
                confirmed_at=version.confirmed_at or version.created_at,
            )
    idea = await session.get(Idea, revision.idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    base = await _latest_base_version(session, idea.id)
    if base.id != revision.base_version_id:
        raise HTTPException(
            status_code=409,
            detail="A newer confirmed version exists; rebuild the revision draft",
        )
    version_number = (
        int(
            await session.scalar(
                select(func.max(IdeaVersion.version_number)).where(
                    IdeaVersion.idea_id == idea.id
                )
            )
            or 0
        )
        + 1
    )
    confirmed_at = datetime.now(UTC)
    after = revision.snapshot.get("after", {})
    version = IdeaVersion(
        idea_id=idea.id,
        version_number=version_number,
        parent_version_id=base.id,
        kind="confirmed",
        snapshot=after,
        confirmed_at=confirmed_at,
    )
    session.add(version)
    await session.flush()
    changed = await session.execute(
        update(RevisionDraft)
        .where(
            RevisionDraft.id == revision.id,
            RevisionDraft.status == "draft",
            RevisionDraft.revision_number == revision.revision_number,
        )
        .values(
            status="confirmed",
            confirmed_version_id=version.id,
            confirmation_key=idempotency_key,
            revision_number=RevisionDraft.revision_number + 1,
            updated_at=confirmed_at,
        )
    )
    if changed.rowcount != 1:
        await session.rollback()
        current = await session.get(RevisionDraft, revision_id)
        if (
            current is not None
            and current.status == "confirmed"
            and current.confirmed_version_id
        ):
            saved_version = await session.get(IdeaVersion, current.confirmed_version_id)
            if saved_version is not None:
                return ConfirmedRevisionResponse(
                    draft=await _revision_response(session, current),
                    confirmed_version_id=saved_version.id,
                    version_number=saved_version.version_number,
                    confirmed_at=saved_version.confirmed_at or saved_version.created_at,
                )
        raise HTTPException(
            status_code=409, detail="Revision draft changed before confirmation"
        )
    await session.commit()
    await session.refresh(revision)
    await session.refresh(version)
    return ConfirmedRevisionResponse(
        draft=await _revision_response(session, revision),
        confirmed_version_id=version.id,
        version_number=version.version_number,
        confirmed_at=version.confirmed_at or version.created_at,
    )
