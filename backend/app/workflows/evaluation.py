"""Checkpointed orchestration across the existing idea evaluation services."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import Literal, NotRequired, TypedDict

from fastapi import HTTPException
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models.domain import (
    ClarificationRound,
    EvaluationSession,
    Finding,
    Idea,
    IdeaVersion,
    Improvement,
    ImprovementDecision,
    RevisionDraft,
)
from app.db.models.domain import (
    IdeaContext as IdeaContextRecord,
)
from app.schemas.ideas import IdeaContext
from app.schemas.improvements import RevisionDraftRequest
from app.schemas.research import ResearchRequest
from app.services import (
    analysis,
    clarifications,
    comparison,
    improvements,
    research,
    rubric,
)
from app.workflows.skeleton import DurableWorkflow, WorkflowRun, WorkflowStateError


class EvaluationState(TypedDict):
    workflow_mode: Literal["evaluation"]
    evaluation_id: str
    idea_id: str
    version_id: str
    idempotency_key: str
    graph_thread_id: str
    input_fingerprint: str
    context_projection: dict[str, object]
    completed_nodes: list[str]
    status: str
    pause_stage: str | None
    clarification_round_id: NotRequired[str]
    improvement_batch_id: NotRequired[str]
    revision_draft_id: NotRequired[str]
    revision_skipped: NotRequired[bool]
    research_query: NotRequired[str]
    result_summary: NotRequired[dict[str, object]]
    error_status: NotRequired[dict[str, object]]


class EvaluationWorkflow(DurableWorkflow):
    """Runs plan.md §8.1 using persisted feature services and LangGraph pauses."""

    async def start_evaluation(self, idea_id: str, idempotency_key: str) -> WorkflowRun:
        if not idempotency_key or len(idempotency_key) > 160:
            raise HTTPException(status_code=422, detail="Invalid idempotency key")
        async with self._session_factory() as session:
            idea = await session.get(Idea, idea_id)
            if idea is None:
                raise HTTPException(status_code=404, detail="Idea not found")
            version = await session.scalar(
                select(IdeaVersion)
                .where(IdeaVersion.idea_id == idea_id, IdeaVersion.kind == "original")
                .order_by(IdeaVersion.version_number, IdeaVersion.id)
            )
            if version is None:
                raise HTTPException(status_code=409, detail="Idea has no saved version")
            context_record = await session.get(IdeaContextRecord, idea_id)
            context = IdeaContext.model_validate(
                context_record.fields_json if context_record else {}
            )
            snapshot = analysis._idea_snapshot(idea, context)
            fingerprint = analysis._fingerprint(snapshot)
            evaluation = await session.scalar(
                select(EvaluationSession).where(
                    EvaluationSession.idea_id == idea_id,
                    EvaluationSession.idempotency_key == idempotency_key,
                )
            )
            if evaluation is not None:
                if evaluation.input_fingerprint != fingerprint:
                    raise HTTPException(
                        status_code=409,
                        detail="Evaluation key conflicts with changed idea context",
                    )
            else:
                evaluation = EvaluationSession(
                    idea_id=idea_id,
                    version_id=version.id,
                    graph_thread_id=str(uuid.uuid4()),
                    draft_revision=idea.draft_revision,
                    idempotency_key=idempotency_key,
                    input_fingerprint=fingerprint,
                    status="queued",
                    budget={"workflow_mode": "evaluation", "pause_stage": None},
                )
                session.add(evaluation)
                try:
                    await session.commit()
                    await session.refresh(evaluation)
                except IntegrityError:
                    await session.rollback()
                    evaluation = await session.scalar(
                        select(EvaluationSession).where(
                            EvaluationSession.idea_id == idea_id,
                            EvaluationSession.idempotency_key == idempotency_key,
                        )
                    )
                    if (
                        evaluation is None
                        or evaluation.input_fingerprint != fingerprint
                    ):
                        raise HTTPException(
                            status_code=409, detail="Evaluation request conflicts"
                        ) from None

            seed: EvaluationState = {
                "workflow_mode": "evaluation",
                "evaluation_id": evaluation.id,
                "idea_id": idea_id,
                "version_id": version.id,
                "idempotency_key": idempotency_key,
                "graph_thread_id": evaluation.graph_thread_id,
                "input_fingerprint": fingerprint,
                "context_projection": snapshot,
                "completed_nodes": [],
                "status": "queued",
                "pause_stage": None,
            }
            config = self._config(evaluation.graph_thread_id)
            async with self._open_main_graph() as graph:
                saved = await graph.aget_state(config)
                if saved.values:
                    return self._main_run(evaluation, saved)
                await graph.ainvoke(seed, config=config)
                return self._main_run(evaluation, await graph.aget_state(config))

    async def resume_evaluation(
        self,
        evaluation_id: str,
        action: Literal["continue", "cancel"],
    ) -> WorkflowRun:
        async with self._session_factory() as session:
            evaluation = await session.get(EvaluationSession, evaluation_id)
            if evaluation is None:
                raise WorkflowStateError("Evaluation does not exist")
            if (evaluation.budget or {}).get("workflow_mode") != "evaluation":
                raise WorkflowStateError("This is not a full evaluation workflow")
            stage = (evaluation.budget or {}).get("pause_stage")
            if action == "continue" and stage == "clarification":
                round_id = (evaluation.budget or {}).get("clarification_round_id")
                round_record = await session.get(ClarificationRound, round_id)
                if round_record is None or round_record.status != "complete":
                    raise WorkflowStateError(
                        "Submit clarification answers before continuing"
                    )
            if action == "continue" and stage == "revision_confirmation":
                revision_id = (evaluation.budget or {}).get("revision_draft_id")
                revision = await session.get(RevisionDraft, revision_id)
                if revision is None or revision.status != "confirmed":
                    raise WorkflowStateError("Confirm the revision before continuing")
            evaluation.status = (
                "cancelled"
                if action == "cancel"
                else "queued"
                if stage == "clarification"
                else "completed"
            )
            await session.commit()
            thread_id = evaluation.graph_thread_id

        config = self._config(thread_id)
        async with self._open_main_graph() as graph:
            saved = await graph.aget_state(config)
            if not saved.values or not any(
                getattr(task, "interrupts", ()) for task in getattr(saved, "tasks", ())
            ):
                raise WorkflowStateError("Workflow is not paused for user input")
            await graph.ainvoke(
                Command(resume={"action": action}),
                config=config,
            )
            snapshot = await graph.aget_state(config)
        async with self._session_factory() as session:
            evaluation = await session.get(EvaluationSession, evaluation_id)
            if evaluation is None:
                raise WorkflowStateError("Evaluation does not exist")
            return self._main_run(evaluation, snapshot)

    async def submit_clarifications(
        self,
        evaluation_id: str,
        round_id: str,
        answers: list[object],
    ) -> WorkflowRun:
        async with self._session_factory() as session:
            evaluation = await session.get(EvaluationSession, evaluation_id)
            round_record = await session.get(ClarificationRound, round_id)
            if (
                evaluation is None
                or round_record is None
                or evaluation.idea_id != round_record.idea_id
                or (evaluation.budget or {}).get("workflow_mode") != "evaluation"
                or (evaluation.budget or {}).get("clarification_round_id") != round_id
            ):
                raise WorkflowStateError(
                    "Clarification round does not belong to this evaluation"
                )
            await clarifications.save_answers(session, round_id, answers)
            idea = await session.get(Idea, evaluation.idea_id)
            context_record = await session.get(IdeaContextRecord, evaluation.idea_id)
            if idea is None:
                raise WorkflowStateError("Evaluation idea no longer exists")
            context = IdeaContext.model_validate(
                context_record.fields_json if context_record else {}
            )
            evaluation.input_fingerprint = analysis._fingerprint(
                analysis._idea_snapshot(idea, context)
            )
            evaluation.draft_revision = idea.draft_revision
            evaluation.status = "queued"
            thread_id = evaluation.graph_thread_id
            await session.commit()

        config = self._config(thread_id)
        async with self._open_main_graph() as graph:
            saved = await graph.aget_state(config)
            if not saved.values or not any(
                getattr(task, "interrupts", ()) for task in getattr(saved, "tasks", ())
            ):
                raise WorkflowStateError("Workflow is not paused for clarification")
            await graph.ainvoke(
                Command(
                    resume={"action": "continue"},
                    update={"input_fingerprint": evaluation.input_fingerprint},
                ),
                config=config,
            )
            snapshot = await graph.aget_state(config)
        async with self._session_factory() as session:
            refreshed = await session.get(EvaluationSession, evaluation_id)
            if refreshed is None:
                raise WorkflowStateError("Evaluation does not exist")
            return self._main_run(refreshed, snapshot)

    @asynccontextmanager
    async def _open_main_graph(self):
        from app.db.checkpoint import open_checkpoint_saver

        async with open_checkpoint_saver(self._checkpointer_path) as saver:
            yield self._build_main_graph(saver)

    def _build_main_graph(self, saver: AsyncSqliteSaver):
        async def load_idea(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "load_idea"):
                return {}
            async with self._session_factory() as session:
                idea = await session.get(Idea, state["idea_id"])
                evaluation = await session.get(
                    EvaluationSession, state["evaluation_id"]
                )
                if idea is None or evaluation is None:
                    return await self._fail(
                        state, "load_idea", "idea_or_evaluation_missing"
                    )
                current_context = await session.get(IdeaContextRecord, idea.id)
                context = IdeaContext.model_validate(
                    current_context.fields_json if current_context else {}
                )
                fingerprint = analysis._fingerprint(
                    analysis._idea_snapshot(idea, context)
                )
                if fingerprint != evaluation.input_fingerprint:
                    return await self._fail(state, "load_idea", "input_changed")
            return await self._finish(
                state,
                "load_idea",
                status="running",
                result_summary={"version_id": state["version_id"]},
            )

        async def context_check(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "context_check"):
                return {}
            try:
                async with self._session_factory() as session:
                    round_result = await clarifications.create_or_get_round(
                        session, state["idea_id"]
                    )
                    round_id = round_result.id
                    question_count = len(round_result.questions)
                    waiting = round_result.status == "open" and question_count > 0
                    patch = await self._finish(
                        state,
                        "context_check",
                        status="waiting_for_clarification" if waiting else "running",
                        result_summary={"question_count": question_count},
                    )
                    patch["clarification_round_id"] = round_id
                    patch["pause_stage"] = "clarification" if waiting else None
                    if waiting:
                        await self._set_main_status(
                            state["evaluation_id"],
                            "waiting_for_clarification",
                            pause_stage="clarification",
                            extra={"clarification_round_id": round_id},
                        )
                    return patch
            except Exception:  # noqa: BLE001 — record only a safe failure state.
                return await self._fail(state, "context_check", "context_check_failed")

        async def clarification_pause(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "clarification"):
                return {}
            action = interrupt(
                {
                    "stage": "clarification",
                    "evaluation_id": state["evaluation_id"],
                    "idea_id": state["idea_id"],
                    "round_id": state.get("clarification_round_id"),
                    "prompt": "Answer, mark not sure, or skip each clarification question to continue.",
                }
            )
            if action.get("action") == "cancel":
                return await self._cancelled(state, "clarification")
            return await self._finish(
                state,
                "clarification",
                status="running",
                pause_stage=None,
                result_summary={"answers_submitted": True},
            )

        async def run_analysis(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "analysis"):
                return {}
            try:
                async with self._session_factory() as session:
                    result = await analysis.run_analysis(
                        session, state["idea_id"], state["idempotency_key"]
                    )
                status = result.status
                patch = await self._finish(
                    state,
                    "analysis",
                    status="waiting_for_provider"
                    if status in {"waiting_for_provider", "failed"}
                    else "running",
                    result_summary={
                        "assessment_incomplete": result.assessment_incomplete,
                        "finding_count": len(result.findings),
                        "provider_id": result.provider_id,
                        "model_id": result.model_id,
                    },
                )
                if status in {"waiting_for_provider", "failed"}:
                    patch["pause_stage"] = "provider_setup"
                    await self._set_main_status(
                        state["evaluation_id"],
                        "waiting_for_provider",
                        pause_stage="provider_setup",
                    )
                return patch
            except Exception:  # noqa: BLE001 — record only a safe failure state.
                return await self._fail(state, "analysis", "analysis_failed")

        async def research_plan(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "research_plan"):
                return {}
            async with self._session_factory() as session:
                idea = await session.get(Idea, state["idea_id"])
                context_record = await session.get(IdeaContextRecord, state["idea_id"])
                context = IdeaContext.model_validate(
                    context_record.fields_json if context_record else {}
                )
                region = (
                    context.region.value if context.region.certainty == "known" else ""
                )
                query = " ".join(
                    part
                    for part in (
                        idea.title if idea else "",
                        idea.idea_type if idea else "",
                        "similar public alternatives",
                        region,
                    )
                    if part
                )[:500]
            patch = await self._finish(
                state,
                "research_plan",
                status="running",
                result_summary={
                    "query_count": 1,
                    "query_basis": "idea title, type and known region",
                },
            )
            patch["research_query"] = query
            return patch

        async def run_search_and_extract(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "search_and_extract"):
                return {}
            try:
                async with self._session_factory() as session:
                    findings = list(
                        (
                            await session.scalars(
                                select(Finding.id)
                                .where(Finding.evaluation_id == state["evaluation_id"])
                                .order_by(Finding.created_at, Finding.id)
                                .limit(20)
                            )
                        ).all()
                    )
                    result = await research.run_research(
                        session,
                        state["idea_id"],
                        f"workflow-search-{state['evaluation_id']}",
                        ResearchRequest(
                            query=state["research_query"], finding_ids=findings
                        ),
                    )
                patch = await self._finish(
                    state,
                    "search_and_extract",
                    status="running",
                    result_summary={
                        "research_status": result.status,
                        "source_count": len(result.sources),
                        "duplicate_count": result.duplicate_count,
                        "rejected_count": result.rejected_count,
                    },
                )
                patch["result_summary"] = {
                    **state.get("result_summary", {}),
                    "research_status": result.status,
                    "source_count": len(result.sources),
                }
                return patch
            except HTTPException as exc:
                if exc.status_code == 409:
                    return await self._finish(
                        state,
                        "search_and_extract",
                        status="running",
                        result_summary={
                            "research_status": "unavailable",
                            "budget_limited": True,
                        },
                    )
                return await self._fail(
                    state, "search_and_extract", "research_request_rejected"
                )
            except Exception:  # noqa: BLE001 — record only a safe failure state.
                return await self._fail(state, "search_and_extract", "research_failed")

        async def evidence_link(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "evidence_link"):
                return {}
            async with self._session_factory() as session:
                from app.db.models.domain import ClaimEvidence, ResearchQuery

                query = await session.scalar(
                    select(ResearchQuery)
                    .where(ResearchQuery.evaluation_id == state["evaluation_id"])
                    .order_by(ResearchQuery.created_at.desc(), ResearchQuery.id.desc())
                )
                linked = (
                    await session.scalar(
                        select(ClaimEvidence.id).where(
                            ClaimEvidence.snapshot_id.in_(
                                select(ClaimEvidence.snapshot_id).where(
                                    ClaimEvidence.finding_id.in_(
                                        select(Finding.id).where(
                                            Finding.evaluation_id
                                            == state["evaluation_id"]
                                        )
                                    )
                                )
                            )
                        )
                    )
                    if query is not None
                    else None
                )
            return await self._finish(
                state,
                "evidence_link",
                status="running",
                result_summary={
                    "evidence_linking": "performed during extraction",
                    "has_linked_evidence": linked is not None,
                },
            )

        async def compare_sources(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "comparison"):
                return {}
            try:
                async with self._session_factory() as session:
                    result = await comparison.get_differentiation(
                        session, state["idea_id"]
                    )
                return await self._finish(
                    state,
                    "comparison",
                    status="running",
                    result_summary={
                        "candidate_count": len(result.candidates),
                        "feature_count": len(result.features),
                        "comparison_is_user_reviewed": True,
                    },
                )
            except HTTPException:
                return await self._finish(
                    state,
                    "comparison",
                    status="running",
                    result_summary={
                        "candidate_count": 0,
                        "feature_count": 0,
                        "comparison_is_user_reviewed": True,
                    },
                )

        async def generate_improvements(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "improvement"):
                return {}
            try:
                async with self._session_factory() as session:
                    result = await improvements.generate_improvements(
                        session,
                        state["idea_id"],
                        f"workflow-improvements-{state['evaluation_id']}",
                    )
                waiting = result.status == "waiting_for_provider"
                patch = await self._finish(
                    state,
                    "improvement",
                    status="waiting_for_provider" if waiting else "running",
                    result_summary={
                        "suggestion_status": result.status,
                        "suggestion_count": len(result.improvements),
                    },
                )
                patch["improvement_batch_id"] = result.id
                if waiting:
                    patch["pause_stage"] = "provider_setup"
                    await self._set_main_status(
                        state["evaluation_id"],
                        "waiting_for_provider",
                        pause_stage="provider_setup",
                    )
                return patch
            except HTTPException:
                return await self._fail(
                    state, "improvement", "improvement_generation_unavailable"
                )
            except Exception:  # noqa: BLE001 — record only a safe failure state.
                return await self._fail(
                    state, "improvement", "improvement_generation_failed"
                )

        async def score_initial_versions(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "initial_rubric"):
                return {}
            try:
                async with self._session_factory() as session:
                    result = await rubric.score_versions(
                        session,
                        state["idea_id"],
                        f"workflow-rubric-initial-{state['evaluation_id']}",
                    )
                waiting = result.status in {"waiting_for_provider", "failed"}
                patch = await self._finish(
                    state,
                    "initial_rubric",
                    status="waiting_for_provider" if waiting else "running",
                    result_summary={
                        "rubric_status": result.status,
                        "version_count": len(result.scores),
                    },
                )
                if waiting:
                    patch["pause_stage"] = "provider_setup"
                    await self._set_main_status(
                        state["evaluation_id"],
                        "waiting_for_provider",
                        pause_stage="provider_setup",
                    )
                return patch
            except Exception:  # noqa: BLE001 — record only a safe failure state.
                return await self._fail(state, "initial_rubric", "rubric_failed")

        async def mark_review_pause(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "mark_human_review"):
                return {}
            await self._set_main_status(
                state["evaluation_id"], "waiting_for_user", pause_stage="human_review"
            )
            return await self._finish(
                state,
                "mark_human_review",
                status="waiting_for_user",
                pause_stage="human_review",
                result_summary={"awaiting": "finding review and improvement decisions"},
            )

        async def human_review(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "human_review"):
                return {}
            action = interrupt(
                {
                    "stage": "human_review",
                    "evaluation_id": state["evaluation_id"],
                    "idea_id": state["idea_id"],
                    "prompt": "Review findings and suggestions, record any decisions, then continue or cancel.",
                    "review_paths": [
                        "research",
                        "differentiation",
                        "findings",
                        "improvements",
                    ],
                }
            )
            if action.get("action") == "cancel":
                return await self._cancelled(state, "human_review")
            await self._set_main_status(
                state["evaluation_id"], "completed", pause_stage=None
            )
            return await self._finish(
                state,
                "human_review",
                status="running",
                pause_stage=None,
                result_summary={"review_resumed": True},
            )

        async def create_selected_revision(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "revision_draft"):
                return {}
            try:
                async with self._session_factory() as session:
                    decision_ids = list(
                        (
                            await session.scalars(
                                select(ImprovementDecision.id)
                                .join(
                                    Improvement,
                                    Improvement.id
                                    == ImprovementDecision.improvement_id,
                                )
                                .where(
                                    Improvement.evaluation_id == state["evaluation_id"],
                                    ImprovementDecision.decision.in_(
                                        ["accepted", "edited"]
                                    ),
                                )
                                .order_by(
                                    ImprovementDecision.decided_at,
                                    ImprovementDecision.id,
                                )
                            )
                        ).all()
                    )
                    if not decision_ids:
                        patch = await self._finish(
                            state,
                            "revision_draft",
                            status="running",
                            result_summary={
                                "revision_skipped": True,
                                "reason": "no accepted or edited decisions",
                            },
                        )
                        patch["revision_skipped"] = True
                        return patch
                    base = await session.scalar(
                        select(IdeaVersion)
                        .where(IdeaVersion.idea_id == state["idea_id"])
                        .order_by(
                            IdeaVersion.version_number.desc(), IdeaVersion.id.desc()
                        )
                    )
                    if base is None:
                        return await self._fail(
                            state, "revision_draft", "base_version_missing"
                        )
                    result = await improvements.create_revision_draft(
                        session,
                        state["idea_id"],
                        f"workflow-revision-{state['evaluation_id']}",
                        RevisionDraftRequest(
                            base_version_id=base.id,
                            decision_ids=decision_ids,
                        ),
                    )
                await self._set_main_status(
                    state["evaluation_id"],
                    "waiting_for_revision_confirmation",
                    pause_stage="revision_confirmation",
                    extra={"revision_draft_id": result.id},
                )
                patch = await self._finish(
                    state,
                    "revision_draft",
                    status="waiting_for_revision_confirmation",
                    pause_stage="revision_confirmation",
                    result_summary={"selected_decision_count": len(decision_ids)},
                )
                patch["revision_draft_id"] = result.id
                return patch
            except HTTPException:
                return await self._fail(
                    state, "revision_draft", "revision_draft_rejected"
                )
            except Exception:  # noqa: BLE001 — record only a safe failure state.
                return await self._fail(
                    state, "revision_draft", "revision_draft_failed"
                )

        async def revision_confirmation(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "revision_confirmation"):
                return {}
            action = interrupt(
                {
                    "stage": "revision_confirmation",
                    "evaluation_id": state["evaluation_id"],
                    "idea_id": state["idea_id"],
                    "revision_draft_id": state.get("revision_draft_id"),
                    "prompt": "Review the before and after snapshots. Confirm the revision before continuing, or cancel.",
                }
            )
            if action.get("action") == "cancel":
                return await self._cancelled(state, "revision_confirmation")
            return await self._finish(
                state,
                "revision_confirmation",
                status="running",
                pause_stage=None,
                result_summary={"revision_confirmed": True},
            )

        async def score_confirmed_versions(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "confirmed_rubric"):
                return {}
            try:
                async with self._session_factory() as session:
                    result = await rubric.score_versions(
                        session,
                        state["idea_id"],
                        f"workflow-rubric-confirmed-{state['evaluation_id']}",
                    )
                waiting = result.status in {"waiting_for_provider", "failed", "partial"}
                patch = await self._finish(
                    state,
                    "confirmed_rubric",
                    status="waiting_for_provider" if waiting else "running",
                    result_summary={
                        "rubric_status": result.status,
                        "version_count": len(result.scores),
                    },
                )
                if waiting:
                    patch["pause_stage"] = "provider_setup"
                    await self._set_main_status(
                        state["evaluation_id"],
                        "waiting_for_provider",
                        pause_stage="provider_setup",
                    )
                return patch
            except Exception:  # noqa: BLE001 — record only a safe failure state.
                return await self._fail(
                    state, "confirmed_rubric", "confirmed_rubric_failed"
                )

        async def complete(state: EvaluationState) -> dict[str, object]:
            if not await self._begin(state, "complete"):
                return {}
            await self._set_main_status(
                state["evaluation_id"], "completed", pause_stage=None
            )
            await self._record_event(
                state["evaluation_id"],
                "workflow:completed",
                "workflow_completed",
                {"status": "completed"},
            )
            return await self._finish(
                state,
                "complete",
                status="completed",
                pause_stage=None,
                result_summary={"workflow_completed": True},
            )

        async def pause_end(state: EvaluationState) -> dict[str, object]:
            return {}

        def after_context(state: EvaluationState) -> str:
            return (
                "clarification_pause"
                if state.get("pause_stage") == "clarification"
                else "analysis"
            )

        def after_analysis(state: EvaluationState) -> str:
            return (
                "pause_end"
                if state.get("status") == "waiting_for_provider"
                else "research_plan"
            )

        def after_improvements(state: EvaluationState) -> str:
            return (
                "pause_end"
                if state.get("status") == "waiting_for_provider"
                else "initial_rubric"
            )

        def after_initial_rubric(state: EvaluationState) -> str:
            return (
                "pause_end"
                if state.get("status") == "waiting_for_provider"
                else "mark_human_review"
            )

        def after_revision(state: EvaluationState) -> str:
            if state.get("status") == "waiting_for_revision_confirmation":
                return "revision_confirmation"
            return "complete"

        def after_confirmation(state: EvaluationState) -> str:
            return (
                "confirmed_rubric" if state.get("status") == "running" else "pause_end"
            )

        def after_confirmed_rubric(state: EvaluationState) -> str:
            return (
                "pause_end"
                if state.get("status") == "waiting_for_provider"
                else "complete"
            )

        builder = StateGraph(EvaluationState)
        nodes = {
            "load_idea": load_idea,
            "context_check": context_check,
            "clarification_pause": clarification_pause,
            "analysis": run_analysis,
            "research_plan": research_plan,
            "search_and_extract": run_search_and_extract,
            "evidence_link": evidence_link,
            "comparison": compare_sources,
            "improvement": generate_improvements,
            "initial_rubric": score_initial_versions,
            "mark_human_review": mark_review_pause,
            "human_review": human_review,
            "revision_draft": create_selected_revision,
            "revision_confirmation": revision_confirmation,
            "confirmed_rubric": score_confirmed_versions,
            "complete": complete,
            "pause_end": pause_end,
        }
        for name, node in nodes.items():
            builder.add_node(name, node)
        builder.add_edge(START, "load_idea")
        builder.add_edge("load_idea", "context_check")
        builder.add_conditional_edges("context_check", after_context)
        builder.add_edge("clarification_pause", "analysis")
        builder.add_conditional_edges("analysis", after_analysis)
        builder.add_edge("research_plan", "search_and_extract")
        builder.add_edge("search_and_extract", "evidence_link")
        builder.add_edge("evidence_link", "comparison")
        builder.add_edge("comparison", "improvement")
        builder.add_conditional_edges("improvement", after_improvements)
        builder.add_conditional_edges("initial_rubric", after_initial_rubric)
        builder.add_edge("mark_human_review", "human_review")
        builder.add_edge("human_review", "revision_draft")
        builder.add_conditional_edges("revision_draft", after_revision)
        builder.add_conditional_edges("revision_confirmation", after_confirmation)
        builder.add_conditional_edges("confirmed_rubric", after_confirmed_rubric)
        builder.add_edge("complete", END)
        builder.add_edge("pause_end", END)
        return builder.compile(checkpointer=saver)

    async def _begin(self, state: EvaluationState, node_key: str) -> bool:
        if node_key in state.get("completed_nodes", []):
            return False
        await self._start_node_run(state["evaluation_id"], node_key)
        await self._record_event(
            state["evaluation_id"],
            f"workflow:{node_key}:started",
            "workflow_node_started",
            {"node": node_key},
        )
        return True

    async def _finish(
        self,
        state: EvaluationState,
        node_key: str,
        *,
        status: str,
        result_summary: dict[str, object],
        pause_stage: str | None = None,
    ) -> dict[str, object]:
        await self._finish_node_run(
            state["evaluation_id"],
            node_key,
            status="succeeded",
            summary=result_summary,
        )
        await self._record_event(
            state["evaluation_id"],
            f"workflow:{node_key}:completed",
            "workflow_node_completed",
            {"node": node_key, "status": status, **result_summary},
        )
        return {
            "status": status,
            "pause_stage": pause_stage,
            "completed_nodes": [*state.get("completed_nodes", []), node_key],
            "result_summary": {
                **state.get("result_summary", {}),
                node_key: result_summary,
            },
        }

    async def _fail(
        self, state: EvaluationState, node_key: str, safe_code: str
    ) -> dict[str, object]:
        await self._finish_node_run(
            state["evaluation_id"],
            node_key,
            status="failed",
            summary={"error": safe_code},
        )
        await self._set_main_status(state["evaluation_id"], "failed", pause_stage=None)
        await self._record_event(
            state["evaluation_id"],
            f"workflow:{node_key}:failed",
            "workflow_node_failed",
            {"node": node_key, "reason": safe_code},
        )
        return {
            "status": "failed",
            "pause_stage": None,
            "completed_nodes": [*state.get("completed_nodes", []), node_key],
            "error_status": {"code": safe_code},
        }

    async def _cancelled(
        self, state: EvaluationState, node_key: str
    ) -> dict[str, object]:
        await self._set_main_status(
            state["evaluation_id"], "cancelled", pause_stage=None
        )
        await self._finish_node_run(
            state["evaluation_id"],
            node_key,
            status="cancelled",
            summary={"cancelled": True},
        )
        await self._record_event(
            state["evaluation_id"],
            f"workflow:{node_key}:cancelled",
            "workflow_cancelled",
            {"node": node_key, "status": "cancelled"},
        )
        return {"status": "cancelled", "pause_stage": None}

    async def _set_main_status(
        self,
        evaluation_id: str,
        status: str,
        *,
        pause_stage: str | None,
        extra: dict[str, object] | None = None,
    ) -> None:
        async with self._session_factory() as session:
            evaluation = await session.get(EvaluationSession, evaluation_id)
            if evaluation is None:
                raise WorkflowStateError("Evaluation does not exist")
            evaluation.status = status
            budget = dict(evaluation.budget or {})
            budget.update({"workflow_mode": "evaluation", "pause_stage": pause_stage})
            if extra:
                budget.update(extra)
            evaluation.budget = budget
            await session.commit()

    @staticmethod
    def _main_run(evaluation: EvaluationSession, snapshot: object) -> WorkflowRun:
        values = getattr(snapshot, "values", {}) or {}
        pending = None
        for task in getattr(snapshot, "tasks", ()):
            for item in getattr(task, "interrupts", ()):
                value = getattr(item, "value", None)
                if isinstance(value, dict):
                    pending = value
                    break
            if pending is not None:
                break
        return WorkflowRun(
            evaluation_id=evaluation.id,
            thread_id=evaluation.graph_thread_id,
            status=str(values.get("status", evaluation.status)),
            completed_nodes=list(values.get("completed_nodes", [])),
            pending_interrupt=pending,
            idea_id=evaluation.idea_id,
            pause_stage=values.get("pause_stage"),
            workflow_mode="evaluation",
        )
