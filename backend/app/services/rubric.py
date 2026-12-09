"""Score saved idea versions consistently and propose bounded validation actions."""

from __future__ import annotations

import hashlib
import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models.domain import (
    EvaluationSession,
    Finding,
    Idea,
    IdeaVersion,
    ResearchQuery,
    RubricRun,
    RubricScore,
    SourceSnapshot,
    ValidationStep,
)
from app.db.models.domain import (
    IdeaContext as IdeaContextRecord,
)
from app.models.contracts import Capability, MessageRole, ModelMessage, ModelRequest
from app.models.registry import EligibleTask
from app.models.router import RouteStatus
from app.schemas.ideas import IdeaContext
from app.schemas.rubric import (
    FORMULA_DESCRIPTION,
    FORMULA_VERSION,
    CriterionAssessment,
    RubricRunResponse,
    ValidationActionRecord,
    VersionAssessment,
    VersionAssessmentRecord,
    VersionRubricRecord,
)
from app.services.model_runtime import build_llm_usage_manager

_SYSTEM_PROMPT = """Assess one saved idea version against the same five criteria: customer clarity, differentiation, feasibility, budget fit, evidence strength.
For each, return a 1-5 rating or null when information is insufficient, a concise explanation, only supplied source snapshot IDs, and what could improve it. These ratings are assessments, never probabilities of success.
When the input has a known customer, known goal, and a stated open assumption, return at least two practical low-cost validation actions. Each action must name that assumption, a low-cost test, what to observe, and the next decision. If context is insufficient, return zero actions and explain why. Label any numerical estimate as an estimate. Do not invent facts, citations, or evidence IDs. Do not reveal private reasoning."""


def _hash(value: object) -> str:
    canonical = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _overall(criteria: list[CriterionAssessment]) -> float | None:
    values = [item.score for item in criteria if item.score is not None]
    return round(sum(values) / len(values), 2) if values else None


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
            detail="Analyze the current draft before scoring its versions",
        )
    return evaluation


async def _run_response(session: AsyncSession, run: RubricRun) -> RubricRunResponse:
    scores = list(
        (
            await session.scalars(
                select(RubricScore)
                .where(RubricScore.run_id == run.id)
                .order_by(RubricScore.created_at, RubricScore.version_id)
            )
        ).all()
    )
    score_responses = []
    for score in scores:
        version = await session.get(IdeaVersion, score.version_id)
        if version is None:
            continue
        criteria_payload = score.criteria
        criteria_items = criteria_payload.get("items", [])
        limitations = list(criteria_payload.get("limitations", []))
        actions = list(
            (
                await session.scalars(
                    select(ValidationStep)
                    .where(ValidationStep.rubric_score_id == score.id)
                    .order_by(ValidationStep.created_at, ValidationStep.id)
                )
            ).all()
        )
        score_responses.append(
            VersionRubricRecord(
                version_id=version.id,
                version_number=version.version_number,
                version_kind=version.kind,
                criteria=[
                    VersionAssessmentRecord.model_validate(item)
                    for item in criteria_items
                ],
                total_score=score.total_score,
                formula_version=score.formula_version,
                provider_id=score.provider_id,
                model_id=score.model_id,
                validation_actions=[
                    ValidationActionRecord(
                        id=item.id,
                        assumption=item.assumption,
                        low_cost_test=item.action,
                        expected_observation=item.observation,
                        next_decision=item.next_decision,
                        evidence_refs=item.evidence_refs or [],
                        status=item.status,
                        created_at=item.created_at,
                    )
                    for item in actions
                ],
                limitations=limitations,
            )
        )
    return RubricRunResponse(
        run_id=run.id,
        evaluation_id=run.evaluation_id,
        status=run.status,
        formula_version=FORMULA_VERSION,
        formula_description=FORMULA_DESCRIPTION,
        limitation=run.limitation,
        scores=score_responses,
    )


async def get_latest_rubric(session: AsyncSession, idea_id: str) -> RubricRunResponse:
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
        workflow_run = await session.scalar(
            select(RubricRun)
            .where(RubricRun.evaluation_id == evaluation.id)
            .order_by(RubricRun.created_at.desc(), RubricRun.id.desc())
        )
        if workflow_run is not None:
            return await _run_response(session, workflow_run)
        raise HTTPException(
            status_code=404,
            detail="No rubric score is saved for the current evaluation",
        )

    evaluation = await _current_evaluation(session, idea)
    run = await session.scalar(
        select(RubricRun)
        .where(RubricRun.evaluation_id == evaluation.id)
        .order_by(RubricRun.created_at.desc(), RubricRun.id.desc())
    )
    if run is None:
        raise HTTPException(
            status_code=404, detail="No rubric score is saved for the current analysis"
        )
    return await _run_response(session, run)


async def score_versions(
    session: AsyncSession,
    idea_id: str,
    idempotency_key: str,
) -> RubricRunResponse:
    if not idempotency_key or len(idempotency_key) > 160:
        raise HTTPException(status_code=422, detail="Invalid idempotency key")
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    evaluation = await _current_evaluation(session, idea)
    versions = list(
        (
            await session.scalars(
                select(IdeaVersion)
                .where(IdeaVersion.idea_id == idea_id)
                .order_by(IdeaVersion.version_number, IdeaVersion.id)
            )
        ).all()
    )
    if not versions:
        raise HTTPException(status_code=409, detail="Idea has no saved versions")
    if len(versions) > 25:
        raise HTTPException(
            status_code=409, detail="Score up to 25 saved versions at a time"
        )

    findings = list(
        (
            await session.scalars(
                select(Finding)
                .where(Finding.evaluation_id == evaluation.id)
                .order_by(Finding.created_at, Finding.id)
            )
        ).all()
    )
    query_id = await session.scalar(
        select(ResearchQuery.id)
        .where(ResearchQuery.evaluation_id == evaluation.id)
        .order_by(ResearchQuery.created_at.desc(), ResearchQuery.id.desc())
    )
    sources = []
    if query_id:
        sources = list(
            (
                await session.scalars(
                    select(SourceSnapshot)
                    .where(SourceSnapshot.research_query_id == query_id)
                    .order_by(SourceSnapshot.retrieved_at.desc(), SourceSnapshot.id)
                )
            ).all()
        )
    context_record = await session.get(IdeaContextRecord, idea_id)
    context = IdeaContext.model_validate(
        context_record.fields_json if context_record else {}
    )
    sufficient_context = (
        context.customer.certainty == "known"
        and context.goal.certainty == "known"
        and any(
            item.finding_type == "assumption" and item.status in {"open", "unresolved"}
            for item in findings
        )
    )
    base_input = {
        "versions": [
            {
                "id": item.id,
                "kind": item.kind,
                "number": item.version_number,
                "snapshot": item.snapshot,
            }
            for item in versions
        ],
        "findings": [
            {
                "id": item.id,
                "type": item.finding_type,
                "title": item.title,
                "explanation": item.explanation,
                "why_it_matters": item.provenance.get("why_it_matters", ""),
                "basis": item.provenance.get("basis", "unknown"),
                "status": item.status,
            }
            for item in findings
        ],
        "sources": [
            {
                "id": item.id,
                "title": item.title,
                "url": item.original_url,
                "excerpt": item.excerpt_text,
                "retrieved_at": item.retrieved_at.isoformat(),
            }
            for item in sources
        ],
        "known_context": context.model_dump(mode="json"),
        "validation_context_sufficient": sufficient_context,
    }
    fingerprint = _hash(base_input)
    previous = await session.scalar(
        select(RubricRun).where(
            RubricRun.evaluation_id == evaluation.id,
            RubricRun.idempotency_key == idempotency_key,
        )
    )
    if previous is not None:
        if previous.input_fingerprint != fingerprint:
            raise HTTPException(
                status_code=409,
                detail="Rubric request key conflicts with saved version inputs",
            )
        if previous.status == "running":
            raise HTTPException(
                status_code=409, detail="Rubric scoring is already running"
            )
        return await _run_response(session, previous)

    run = RubricRun(
        evaluation_id=evaluation.id,
        idempotency_key=idempotency_key,
        input_fingerprint=fingerprint,
        status="running",
    )
    session.add(run)
    await session.flush()
    await session.commit()
    try:
        manager = build_llm_usage_manager(
            async_sessionmaker(bind=session.bind, expire_on_commit=False)
        )
    except (TypeError, ValueError):
        run.status = "failed"
        run.limitation = "Model settings are invalid. Review settings before starting a new scoring run."
        await session.commit()
        return await _run_response(session, run)
    overall_limitations: list[str] = []
    for version_index, version in enumerate(versions):
        score_input = {
            "version": {
                "id": version.id,
                "number": version.version_number,
                "kind": version.kind,
                "snapshot": version.snapshot,
            },
            **{key: value for key, value in base_input.items() if key != "versions"},
        }
        request = ModelRequest(
            messages=[
                ModelMessage(role=MessageRole.SYSTEM, content=_SYSTEM_PROMPT),
                ModelMessage(
                    role=MessageRole.USER,
                    content=json.dumps(score_input, ensure_ascii=False, sort_keys=True),
                ),
            ],
            required_capabilities=frozenset({Capability.CHAT, Capability.JSON_SCHEMA}),
            output_model=VersionAssessment,
            max_output_tokens=2400,
            temperature=0.15,
        )
        try:
            result = await manager.execute(
                EligibleTask.SCORING,
                request,
                session_key=evaluation.id,
                idempotency_key=f"rubric:{run.id}:{version.id}",
                prompt_version="readiness-rubric-v1",
                schema_version="version-assessment-v1",
            )
        except Exception:  # noqa: BLE001 — provider/runtime details are not returned.
            run.status = "partial" if version_index else "failed"
            run.limitation = "Scoring could not complete. Saved scores remain available; review model settings and try a new run."
            await session.commit()
            return await _run_response(session, run)
        outcome = result.outcome
        if outcome.status != RouteStatus.COMPLETED or outcome.response is None:
            run.status = "partial" if version_index else "waiting_for_provider"
            run.limitation = "No configured model completed all version scores. Saved work remains available; check model settings and try a new run."
            await session.commit()
            return await _run_response(session, run)
        assessment = outcome.response.structured_output
        if not isinstance(assessment, VersionAssessment):
            run.status = "partial" if version_index else "failed"
            run.limitation = "A version returned no validated rubric output. Saved work remains available."
            await session.commit()
            return await _run_response(session, run)
        if not all(
            set(item.evidence_refs).issubset({source.id for source in sources})
            for item in assessment.criteria
        ):
            run.status = "partial" if version_index else "failed"
            run.limitation = "A model returned evidence outside the current research set. That version was not saved."
            await session.commit()
            return await _run_response(session, run)
        if sufficient_context and len(assessment.validation_actions) < 2:
            run.status = "partial" if version_index else "failed"
            run.limitation = "The model did not return the two practical validation actions required for this context. That version was not saved."
            await session.commit()
            return await _run_response(session, run)
        allowed_evidence_ids = {source.id for source in sources}
        if any(
            not set(action.evidence_refs).issubset(allowed_evidence_ids)
            for action in assessment.validation_actions
        ):
            run.status = "partial" if version_index else "failed"
            run.limitation = "A validation action cited evidence outside the current research set. That version was not saved."
            await session.commit()
            return await _run_response(session, run)
        if not sufficient_context and not assessment.validation_actions:
            assessment.limitations.append(
                "Not enough context is available to suggest two practical validation actions yet; the customer, goal, and open assumption must be known."
            )
        score = RubricScore(
            evaluation_id=evaluation.id,
            version_id=version.id,
            run_id=run.id,
            criteria={
                "items": [item.model_dump(mode="json") for item in assessment.criteria],
                "limitations": assessment.limitations,
            },
            formula_version=FORMULA_VERSION,
            total_score=_overall(assessment.criteria),
            provider_id=outcome.response.provider_id,
            model_id=outcome.response.model_id,
            input_fingerprint=_hash(score_input),
        )
        session.add(score)
        await session.flush()
        for action in assessment.validation_actions:
            session.add(
                ValidationStep(
                    rubric_score_id=score.id,
                    assumption=action.assumption,
                    action=action.low_cost_test,
                    observation=action.expected_observation,
                    next_decision=action.next_decision,
                    evidence_refs=action.evidence_refs,
                    status="proposed",
                )
            )
        await session.commit()
        overall_limitations.extend(assessment.limitations)

    run.status = "completed"
    run.limitation = " ".join(dict.fromkeys(overall_limitations)) or None
    await session.commit()
    await session.refresh(run)
    return await _run_response(session, run)
