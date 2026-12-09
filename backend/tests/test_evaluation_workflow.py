from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from functools import wraps
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from test_workflow_skeleton import make_workflow_store

from app.db.models.domain import (
    EvaluationEvent,
    EvaluationSession,
    Finding,
    IdeaVersion,
    Improvement,
    ImprovementBatch,
    ImprovementDecision,
    NodeRun,
    RevisionDraft,
    RubricRun,
)
from app.schemas.clarifications import ClarificationAnswerInput
from app.services.improvements import confirm_revision_draft, get_improvements
from app.services.rubric import get_latest_rubric
from app.workflows.evaluation import EvaluationWorkflow


def async_test[T](function: Callable[..., Awaitable[T]]) -> Callable[..., T]:
    @wraps(function)
    def run(*args: object, **kwargs: object) -> T:
        return asyncio.run(function(*args, **kwargs))

    return run


def test_full_evaluation_resumes_through_clarification_review_and_confirmation(
    tmp_path: Path, monkeypatch
) -> None:
    engine, session_factory, checkpoint_path, _seed_id, _domain_path = (
        make_workflow_store(tmp_path)
    )
    generated_batches: list[str] = []
    rubric_keys: list[str] = []

    async def generate_improvements(
        session: AsyncSession, idea_id: str, idempotency_key: str, *, count: int = 6
    ):
        evaluation = await session.scalar(
            select(EvaluationSession)
            .where(
                EvaluationSession.idea_id == idea_id,
                EvaluationSession.status.in_(["completed", "incomplete"]),
            )
            .order_by(EvaluationSession.created_at.desc())
        )
        assert evaluation is not None
        batch = ImprovementBatch(
            evaluation_id=evaluation.id,
            idempotency_key=idempotency_key,
            input_fingerprint="f" * 64,
            status="completed",
        )
        session.add(batch)
        await session.commit()
        generated_batches.append(batch.id)
        return SimpleNamespace(
            id=batch.id, status="completed", improvements=[], limitation=None
        )

    async def score_versions(session: AsyncSession, idea_id: str, idempotency_key: str):
        evaluation = await session.scalar(
            select(EvaluationSession)
            .where(
                EvaluationSession.idea_id == idea_id,
                EvaluationSession.status.in_(["completed", "incomplete"]),
            )
            .order_by(EvaluationSession.created_at.desc())
        )
        assert evaluation is not None
        run = RubricRun(
            evaluation_id=evaluation.id,
            idempotency_key=idempotency_key,
            input_fingerprint="b" * 64,
            status="completed",
        )
        session.add(run)
        await session.commit()
        rubric_keys.append(idempotency_key)
        return SimpleNamespace(status="completed", scores=[SimpleNamespace()])

    monkeypatch.setattr(
        "app.workflows.evaluation.improvements.generate_improvements",
        generate_improvements,
    )
    monkeypatch.setattr(
        "app.workflows.evaluation.rubric.score_versions", score_versions
    )

    async def exercise() -> None:
        try:
            workflow = EvaluationWorkflow(
                session_factory=session_factory,
                checkpointer_path=checkpoint_path,
            )
            waiting = await workflow.start_evaluation("idea-1", "full-run-1")
            assert waiting.status == "waiting_for_clarification"
            assert waiting.pause_stage == "clarification"
            assert waiting.pending_interrupt is not None
            assert waiting.completed_nodes == ["load_idea", "context_check"]

            async with session_factory() as session:
                round_id = (waiting.pending_interrupt or {}).get("round_id")
                from app.db.models.domain import ClarificationRound

                round_record = await session.get(ClarificationRound, round_id)
                assert round_record is not None
                answers = [
                    ClarificationAnswerInput(
                        question_id=question["question_id"], choice="not_sure"
                    )
                    for question in round_record.questions
                ]
            review = await workflow.submit_clarifications(
                waiting.evaluation_id, str(round_id), answers
            )
            assert review.status == "waiting_for_user"
            assert review.pause_stage == "human_review"
            assert "analysis" in review.completed_nodes
            assert "search_and_extract" in review.completed_nodes
            assert len(generated_batches) == 1
            assert rubric_keys == [f"workflow-rubric-initial-{review.evaluation_id}"]

            async with session_factory() as session:
                visible_suggestions = await get_improvements(session, "idea-1")
                assert visible_suggestions.id == generated_batches[0]
                visible_rubric = await get_latest_rubric(session, "idea-1")
                assert visible_rubric.status == "completed"

            async with session_factory() as session:
                evaluation = await session.get(EvaluationSession, review.evaluation_id)
                finding = await session.scalar(
                    select(Finding).where(Finding.evaluation_id == review.evaluation_id)
                )
                original = await session.scalar(
                    select(IdeaVersion).where(
                        IdeaVersion.idea_id == "idea-1",
                        IdeaVersion.kind == "original",
                    )
                )
                assert (
                    evaluation is not None
                    and finding is not None
                    and original is not None
                )
                improvement = Improvement(
                    evaluation_id=evaluation.id,
                    finding_id=finding.id,
                    batch_id=generated_batches[0],
                    title="Keep the pilot small",
                    description="Limit the first test to one neighborhood.",
                    expected_effect="Learn with less operating effort.",
                    related_finding_ids=[finding.id],
                    provenance={"basis": "ai_assessment"},
                )
                session.add(improvement)
                await session.flush()
                decision = ImprovementDecision(
                    improvement_id=improvement.id,
                    decision="accepted",
                    edited_text=None,
                    rationale=None,
                    revision_number=1,
                )
                session.add(decision)
                await session.commit()

            confirmation = await workflow.resume_evaluation(
                review.evaluation_id, "continue"
            )
            assert confirmation.status == "waiting_for_revision_confirmation"
            assert confirmation.pause_stage == "revision_confirmation"
            assert "revision_draft" in confirmation.completed_nodes

            async with session_factory() as session:
                evaluation = await session.get(EvaluationSession, review.evaluation_id)
                assert evaluation is not None
                revision_id = (evaluation.budget or {}).get("revision_draft_id")
                confirmed = await confirm_revision_draft(
                    session, str(revision_id), "test-confirmation-1"
                )
                assert confirmed.draft.status == "confirmed"

            complete = await workflow.resume_evaluation(
                review.evaluation_id, "continue"
            )
            assert complete.status == "completed"
            assert complete.pause_stage is None
            assert "confirmed_rubric" in complete.completed_nodes
            assert rubric_keys == [
                f"workflow-rubric-initial-{complete.evaluation_id}",
                f"workflow-rubric-confirmed-{complete.evaluation_id}",
            ]
            async with session_factory() as session:
                final_rubric = await get_latest_rubric(session, "idea-1")
                assert final_rubric.evaluation_id == complete.evaluation_id
                assert final_rubric.status == "completed"

            replay = await workflow.start_evaluation("idea-1", "full-run-1")
            assert replay.status == "completed"
            assert len(generated_batches) == 1
            assert len(rubric_keys) == 2

            async with session_factory() as session:
                saved = await session.get(EvaluationSession, complete.evaluation_id)
                versions = list(
                    (
                        await session.scalars(
                            select(IdeaVersion)
                            .where(IdeaVersion.idea_id == "idea-1")
                            .order_by(IdeaVersion.version_number)
                        )
                    ).all()
                )
                runs = list(
                    (
                        await session.scalars(
                            select(NodeRun).where(
                                NodeRun.evaluation_id == complete.evaluation_id
                            )
                        )
                    ).all()
                )
                events = list(
                    (
                        await session.scalars(
                            select(EvaluationEvent)
                            .where(
                                EvaluationEvent.evaluation_id == complete.evaluation_id
                            )
                            .order_by(EvaluationEvent.sequence_number)
                        )
                    ).all()
                )
                revision = await session.get(RevisionDraft, str(revision_id))
                assert saved is not None and saved.status == "completed"
                assert [version.kind for version in versions] == [
                    "original",
                    "confirmed",
                ]
                assert revision is not None and revision.status == "confirmed"
                assert all(run.status == "succeeded" for run in runs)
                assert any(event.event_type == "workflow_completed" for event in events)
        finally:
            await engine.dispose()

    asyncio.run(exercise())


def test_provider_unavailability_saves_progress_and_pauses_safely(
    tmp_path: Path, monkeypatch
) -> None:
    engine, session_factory, checkpoint_path, _seed_id, _domain_path = (
        make_workflow_store(tmp_path)
    )

    async def unavailable_analysis(*_args, **_kwargs):
        return SimpleNamespace(
            status="waiting_for_provider",
            assessment_incomplete=True,
            findings=[],
            provider_id=None,
            model_id=None,
        )

    monkeypatch.setattr(
        "app.workflows.evaluation.analysis.run_analysis", unavailable_analysis
    )

    async def exercise() -> None:
        try:
            workflow = EvaluationWorkflow(
                session_factory=session_factory,
                checkpointer_path=checkpoint_path,
            )
            waiting = await workflow.start_evaluation("idea-1", "provider-paused-run")
            assert waiting.pause_stage == "clarification"

            async with session_factory() as session:
                from app.db.models.domain import ClarificationRound

                round_record = await session.get(
                    ClarificationRound,
                    (waiting.pending_interrupt or {}).get("round_id"),
                )
                assert round_record is not None
                answers = [
                    ClarificationAnswerInput(
                        question_id=question["question_id"], choice="not_sure"
                    )
                    for question in round_record.questions
                ]

            paused = await workflow.submit_clarifications(
                waiting.evaluation_id, round_record.id, answers
            )
            assert paused.status == "waiting_for_provider"
            assert paused.pause_stage == "provider_setup"
            assert paused.completed_nodes == [
                "load_idea",
                "context_check",
                "clarification",
                "analysis",
            ]
            async with session_factory() as session:
                saved = await session.get(EvaluationSession, paused.evaluation_id)
                runs = list(
                    (
                        await session.scalars(
                            select(NodeRun).where(
                                NodeRun.evaluation_id == paused.evaluation_id
                            )
                        )
                    ).all()
                )
                assert saved is not None and saved.status == "waiting_for_provider"
                assert saved.budget["pause_stage"] == "provider_setup"
                assert [run.node_key for run in runs] == [
                    "load_idea",
                    "context_check",
                    "clarification",
                    "analysis",
                ]
        finally:
            await engine.dispose()

    asyncio.run(exercise())
