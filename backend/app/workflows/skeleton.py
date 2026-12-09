"""Typed, checkpointed workflow foundation with explicit user pause/resume."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.checkpoint import checkpoint_path, open_checkpoint_saver
from app.db.database import SessionFactory
from app.db.models.domain import (
    EvaluationEvent,
    EvaluationSession,
    Idea,
    IdeaVersion,
    NodeRun,
)


class WorkflowState(TypedDict):
    evaluation_id: str
    idea_id: str
    version_id: str
    work_input: str
    context_projection: dict[str, object]
    input_fingerprint: str
    artifact_ids: list[str]
    budget_counters: dict[str, int]
    attempt_state: dict[str, object]
    pause_state: dict[str, object] | None
    error_status: dict[str, object] | None
    status: str
    completed_nodes: list[str]
    work_result: NotRequired[str]
    user_action: NotRequired[str]


class WorkflowDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["continue", "cancel"]


class WorkflowStateError(Exception):
    """Raised when resume/cancel does not match the saved workflow state."""


class WorkflowRun(BaseModel):
    evaluation_id: str
    thread_id: str
    status: str
    completed_nodes: list[str]
    work_result: str | None = None
    pending_interrupt: dict[str, object] | None = None
    idea_id: str | None = None
    pause_stage: str | None = None
    workflow_mode: Literal["skeleton", "evaluation"] = "skeleton"


WorkHook = Callable[[str], Awaitable[str]]


class DurableWorkflow:
    """Runs a small deterministic graph against supported SQLite checkpoints."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession] = SessionFactory,
        checkpointer_path: Path | str | None = None,
        work_hook: WorkHook | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._checkpointer_path = checkpoint_path(checkpointer_path)
        self._work_hook = work_hook or self._default_work

    @staticmethod
    async def _default_work(work_input: str) -> str:
        # Phase 9 deliberately does no model or research work.
        return f"workflow skeleton completed deterministic work for {len(work_input)} characters"

    async def start(self, evaluation_id: str, work_input: str) -> WorkflowRun:
        (
            thread_id,
            idea_id,
            version_id,
            projection,
            fingerprint,
        ) = await self._workflow_context(evaluation_id, work_input)
        config = self._config(thread_id)
        async with open_checkpoint_saver(self._checkpointer_path) as saver:
            graph = self._build_graph(saver)
            snapshot = await graph.aget_state(config)
            if snapshot.values:
                if snapshot.values.get("input_fingerprint") != fingerprint:
                    raise WorkflowStateError(
                        "Evaluation input changed; start a new evaluation"
                    )
                return self._run_from_snapshot(evaluation_id, thread_id, snapshot)
            initial: WorkflowState = {
                "evaluation_id": evaluation_id,
                "idea_id": idea_id,
                "version_id": version_id,
                "work_input": work_input,
                "context_projection": projection,
                "input_fingerprint": fingerprint,
                "artifact_ids": [],
                "budget_counters": {"model_dispatches": 0, "tool_calls": 0},
                "attempt_state": {},
                "pause_state": None,
                "error_status": None,
                "status": "queued",
                "completed_nodes": [],
            }
            await graph.ainvoke(initial, config=config)
            return self._run_from_snapshot(
                evaluation_id, thread_id, await graph.aget_state(config)
            )

    async def resume(
        self, evaluation_id: str, action: Literal["continue", "cancel"]
    ) -> WorkflowRun:
        return await self._continue(evaluation_id, action)

    async def cancel(self, evaluation_id: str) -> WorkflowRun:
        return await self._continue(evaluation_id, "cancel")

    async def _continue(
        self, evaluation_id: str, action: Literal["continue", "cancel"]
    ) -> WorkflowRun:
        thread_id = await self._thread_id(evaluation_id)
        config = self._config(thread_id)
        async with open_checkpoint_saver(self._checkpointer_path) as saver:
            graph = self._build_graph(saver)
            snapshot = await graph.aget_state(config)
            if not snapshot.values or not self._snapshot_is_interrupted(snapshot):
                raise WorkflowStateError("Workflow is not paused for user input")
            await graph.ainvoke(
                Command(resume=WorkflowDecision(action=action).model_dump()),
                config=config,
            )
            return self._run_from_snapshot(
                evaluation_id, thread_id, await graph.aget_state(config)
            )

    async def _workflow_context(
        self, evaluation_id: str, work_input: str
    ) -> tuple[str, str, str, dict[str, object], str]:
        async with self._session_factory() as session:
            evaluation = await session.get(EvaluationSession, evaluation_id)
            if evaluation is None:
                raise WorkflowStateError("Evaluation does not exist")
            idea = await session.get(Idea, evaluation.idea_id)
            version = await session.get(IdeaVersion, evaluation.version_id)
            if idea is None or version is None:
                raise WorkflowStateError("Evaluation references missing idea data")
            projection: dict[str, object] = {
                "title": idea.title,
                "idea_type": idea.idea_type,
                "snapshot": version.snapshot,
            }
            canonical = json.dumps(
                {"work_input": work_input, "context_projection": projection},
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
            )
            fingerprint = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            return (
                evaluation.graph_thread_id,
                evaluation.idea_id,
                evaluation.version_id,
                projection,
                fingerprint,
            )

    async def _thread_id(self, evaluation_id: str) -> str:
        async with self._session_factory() as session:
            evaluation = await session.get(EvaluationSession, evaluation_id)
            if evaluation is None:
                raise WorkflowStateError("Evaluation does not exist")
            return evaluation.graph_thread_id

    def _build_graph(self, saver: AsyncSqliteSaver):
        async def work_node(state: WorkflowState) -> dict[str, object]:
            evaluation_id = state["evaluation_id"]
            if "skeleton_work" in state.get("completed_nodes", []):
                return {}
            if not await self._start_node_run(evaluation_id, "skeleton_work"):
                return {
                    "status": "work_completed",
                    "completed_nodes": [
                        *state.get("completed_nodes", []),
                        "skeleton_work",
                    ],
                }
            try:
                result = await self._work_hook(state["work_input"])
            except Exception:
                await self._finish_node_run(
                    evaluation_id,
                    "skeleton_work",
                    status="failed",
                    summary={"error": "deterministic_work_failed"},
                )
                raise
            await self._finish_node_run(
                evaluation_id,
                "skeleton_work",
                status="succeeded",
                summary={"completed": True},
            )
            await self._record_event(
                evaluation_id,
                "skeleton-work-completed",
                "workflow_work_completed",
                {"node": "skeleton_work", "completed": True},
            )
            return {
                "status": "work_completed",
                "work_result": result,
                "completed_nodes": [*state.get("completed_nodes", []), "skeleton_work"],
            }

        async def mark_waiting_node(state: WorkflowState) -> dict[str, object]:
            evaluation_id = state["evaluation_id"]
            await self._set_evaluation_status(evaluation_id, "waiting_for_user")
            await self._record_event(
                evaluation_id,
                "workflow-waiting-for-user",
                "workflow_waiting_for_user",
                {"node": "await_user", "status": "paused"},
            )
            return {
                "status": "waiting_for_user",
                "pause_state": {"reason": "explicit_user_decision"},
            }

        async def await_user_node(state: WorkflowState) -> dict[str, object]:
            # Keep interrupt first in this node: LangGraph restarts the node on resume.
            decision = interrupt(
                {
                    "evaluation_id": state["evaluation_id"],
                    "prompt": "Continue this workflow or cancel it?",
                    "allowed_actions": ["continue", "cancel"],
                },
                response_schema=WorkflowDecision,
            )
            action = decision.action
            evaluation_id = state["evaluation_id"]
            event_name = (
                "workflow_cancelled" if action == "cancel" else "workflow_resumed"
            )
            await self._set_evaluation_status(
                evaluation_id, "cancelled" if action == "cancel" else "running"
            )
            await self._record_event(
                evaluation_id,
                f"workflow-user-action-{action}",
                event_name,
                {"action": action},
            )
            return {
                "status": "cancelled" if action == "cancel" else "resumed",
                "user_action": action,
            }

        async def finish_node(state: WorkflowState) -> dict[str, object]:
            evaluation_id = state["evaluation_id"]
            await self._set_evaluation_status(evaluation_id, "completed")
            await self._record_event(
                evaluation_id,
                "workflow-completed",
                "workflow_completed",
                {"status": "completed"},
            )
            await self._finish_node_run(
                evaluation_id,
                "workflow_finish",
                status="succeeded",
                summary={"completed": True},
            )
            return {
                "status": "completed",
                "completed_nodes": [
                    *state.get("completed_nodes", []),
                    "workflow_finish",
                ],
            }

        def route_after_user(state: WorkflowState) -> str:
            return "finish" if state.get("status") == "resumed" else "cancelled"

        async def cancelled_node(state: WorkflowState) -> dict[str, object]:
            return {"status": "cancelled"}

        builder = StateGraph(WorkflowState)
        builder.add_node("skeleton_work", work_node)
        builder.add_node("mark_waiting", mark_waiting_node)
        builder.add_node("await_user", await_user_node)
        builder.add_node("finish", finish_node)
        builder.add_node("cancelled", cancelled_node)
        builder.add_edge(START, "skeleton_work")
        builder.add_edge("skeleton_work", "mark_waiting")
        builder.add_edge("mark_waiting", "await_user")
        builder.add_conditional_edges(
            "await_user",
            route_after_user,
            {"finish": "finish", "cancelled": "cancelled"},
        )
        builder.add_edge("finish", END)
        builder.add_edge("cancelled", END)
        return builder.compile(checkpointer=saver)

    async def _start_node_run(self, evaluation_id: str, node_key: str) -> bool:
        node_id = self._stable_id(f"node:{evaluation_id}:{node_key}")
        async with self._session_factory() as session:
            node_run = await session.get(NodeRun, node_id)
            if node_run is not None and node_run.status == "succeeded":
                return False
            if node_run is None:
                node_run = NodeRun(
                    id=node_id,
                    evaluation_id=evaluation_id,
                    node_key=node_key,
                    status="running",
                    started_at=datetime.now(UTC),
                    summary={},
                )
                session.add(node_run)
            else:
                node_run.status = "running"
                node_run.started_at = datetime.now(UTC)
                node_run.finished_at = None
            await session.commit()
        return True

    async def _finish_node_run(
        self,
        evaluation_id: str,
        node_key: str,
        *,
        status: str,
        summary: dict[str, object],
    ) -> None:
        node_id = self._stable_id(f"node:{evaluation_id}:{node_key}")
        async with self._session_factory() as session:
            node_run = await session.get(NodeRun, node_id)
            if node_run is None:
                node_run = NodeRun(
                    id=node_id,
                    evaluation_id=evaluation_id,
                    node_key=node_key,
                    status=status,
                    started_at=datetime.now(UTC),
                    summary=summary,
                )
                session.add(node_run)
            else:
                node_run.status = status
                node_run.finished_at = datetime.now(UTC)
                node_run.summary = summary
            await session.commit()

    async def _record_event(
        self,
        evaluation_id: str,
        event_key: str,
        event_type: str,
        summary: dict[str, object],
    ) -> None:
        event_id = self._stable_id(f"event:{evaluation_id}:{event_key}")
        async with self._session_factory() as session:
            existing = await session.get(EvaluationEvent, event_id)
            if existing is not None:
                return
            latest_sequence = await session.scalar(
                select(func.max(EvaluationEvent.sequence_number)).where(
                    EvaluationEvent.evaluation_id == evaluation_id
                )
            )
            session.add(
                EvaluationEvent(
                    id=event_id,
                    evaluation_id=evaluation_id,
                    sequence_number=int(latest_sequence or 0) + 1,
                    event_type=event_type,
                    summary=summary,
                )
            )
            try:
                await session.commit()
            except Exception:
                await session.rollback()
                if await session.get(EvaluationEvent, event_id) is None:
                    raise

    async def _set_evaluation_status(self, evaluation_id: str, status: str) -> None:
        async with self._session_factory() as session:
            evaluation = await session.get(EvaluationSession, evaluation_id)
            if evaluation is None:
                raise WorkflowStateError("Evaluation does not exist")
            evaluation.status = status
            await session.commit()

    @staticmethod
    def _config(thread_id: str) -> dict[str, dict[str, str]]:
        return {"configurable": {"thread_id": thread_id}}

    @staticmethod
    def _stable_id(value: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"devia:{value}"))

    @staticmethod
    def _snapshot_is_interrupted(snapshot: object) -> bool:
        return any(
            getattr(task, "interrupts", ()) for task in getattr(snapshot, "tasks", ())
        )

    @staticmethod
    def _run_from_snapshot(
        evaluation_id: str, thread_id: str, snapshot: object
    ) -> WorkflowRun:
        values = getattr(snapshot, "values", {}) or {}
        pending: dict[str, object] | None = None
        for task in getattr(snapshot, "tasks", ()):
            for item in getattr(task, "interrupts", ()):
                value = getattr(item, "value", None)
                if isinstance(value, dict):
                    pending = value
                    break
            if pending is not None:
                break
        return WorkflowRun(
            evaluation_id=evaluation_id,
            thread_id=thread_id,
            status=str(values.get("status", "unknown")),
            completed_nodes=list(values.get("completed_nodes", [])),
            work_result=values.get("work_result"),
            pending_interrupt=pending,
            idea_id=values.get("idea_id"),
            pause_stage=values.get("pause_stage"),
            workflow_mode=str(values.get("workflow_mode", "skeleton")),
        )
