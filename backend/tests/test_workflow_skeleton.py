import asyncio
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker
from test_persistence import upgrade_database

from app.db.database import create_domain_engine
from app.db.models.domain import (
    EvaluationEvent,
    EvaluationSession,
    Idea,
    IdeaVersion,
    NodeRun,
)
from app.workflows.skeleton import DurableWorkflow, WorkflowStateError


def make_workflow_store(tmp_path: Path):
    domain_path = tmp_path / "domain.db"
    checkpoint_path = tmp_path / "graph-checkpoints.db"
    upgrade_database(domain_path)
    url = URL.create(
        "sqlite+aiosqlite",
        database=str(domain_path.resolve()).replace("\\", "/"),
    )
    engine = create_domain_engine(str(url))
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def seed() -> str:
        async with session_factory() as session:
            idea = Idea(
                id="idea-1",
                title="Sample idea",
                idea_type="service",
                current_draft={"description": "A local example"},
            )
            version = IdeaVersion(
                id="version-1",
                idea_id=idea.id,
                version_number=1,
                kind="original",
                snapshot={"description": "A local example"},
            )
            evaluation = EvaluationSession(
                id="evaluation-1",
                idea_id=idea.id,
                version_id=version.id,
                graph_thread_id="thread-1",
                status="queued",
            )
            session.add(idea)
            await session.flush()
            session.add(version)
            await session.flush()
            session.add(evaluation)
            await session.commit()
        return "evaluation-1"

    evaluation_id = asyncio.run(seed())
    return engine, session_factory, checkpoint_path, evaluation_id, domain_path


def test_checkpoint_restart_resumes_without_repeating_completed_work(
    tmp_path: Path,
) -> None:
    engine, session_factory, checkpoint_path, evaluation_id, domain_path = (
        make_workflow_store(tmp_path)
    )
    work_calls = 0

    async def deterministic_work(value: str) -> str:
        nonlocal work_calls
        work_calls += 1
        return f"processed:{value}"

    async def exercise() -> None:
        nonlocal work_calls
        try:
            first_process = DurableWorkflow(
                session_factory=session_factory,
                checkpointer_path=checkpoint_path,
                work_hook=deterministic_work,
            )
            paused = await first_process.start(evaluation_id, "safe fixture")
            assert paused.status == "waiting_for_user"
            assert paused.pending_interrupt is not None
            assert paused.completed_nodes == ["skeleton_work"]
            assert work_calls == 1

            # Repeated start and a new service object recover the saved checkpoint.
            repeated_start = await first_process.start(evaluation_id, "safe fixture")
            assert repeated_start.status == "waiting_for_user"
            assert work_calls == 1
            with pytest.raises(WorkflowStateError, match="input changed"):
                await first_process.start(evaluation_id, "changed fixture")
            assert work_calls == 1

            restarted_process = DurableWorkflow(
                session_factory=session_factory,
                checkpointer_path=checkpoint_path,
                work_hook=deterministic_work,
            )
            completed = await restarted_process.resume(evaluation_id, "continue")
            assert completed.status == "completed"
            assert completed.work_result == "processed:safe fixture"
            assert "skeleton_work" in completed.completed_nodes
            assert "workflow_finish" in completed.completed_nodes
            assert work_calls == 1

            with pytest.raises(WorkflowStateError, match="not paused"):
                await restarted_process.resume(evaluation_id, "continue")
            assert work_calls == 1

            async with session_factory() as session:
                evaluation = await session.get(EvaluationSession, evaluation_id)
                events = list(
                    (
                        await session.scalars(
                            select(EvaluationEvent)
                            .where(EvaluationEvent.evaluation_id == evaluation_id)
                            .order_by(EvaluationEvent.sequence_number)
                        )
                    ).all()
                )
                node_runs = list(
                    (
                        await session.scalars(
                            select(NodeRun).where(
                                NodeRun.evaluation_id == evaluation_id
                            )
                        )
                    ).all()
                )
                assert evaluation is not None and evaluation.status == "completed"
                assert [event.event_type for event in events] == [
                    "workflow_work_completed",
                    "workflow_waiting_for_user",
                    "workflow_resumed",
                    "workflow_completed",
                ]
                assert [event.sequence_number for event in events] == [1, 2, 3, 4]
                assert len(node_runs) == 2
                work_run = next(
                    run for run in node_runs if run.node_key == "skeleton_work"
                )
                assert work_run.status == "succeeded"

            with sqlite3.connect(domain_path) as connection:
                domain_tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
            with sqlite3.connect(checkpoint_path) as connection:
                graph_tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
            assert "evaluation_events" in domain_tables
            assert "checkpoints" in graph_tables
            assert "ideas" not in graph_tables
            assert "checkpoints" not in domain_tables
        finally:
            await engine.dispose()

    asyncio.run(exercise())


def test_explicit_cancel_resumes_paused_graph_as_cancelled(tmp_path: Path) -> None:
    engine, session_factory, checkpoint_path, evaluation_id, _ = make_workflow_store(
        tmp_path
    )

    async def exercise() -> None:
        try:
            workflow = DurableWorkflow(
                session_factory=session_factory,
                checkpointer_path=checkpoint_path,
            )
            paused = await workflow.start(evaluation_id, "cancel fixture")
            assert paused.status == "waiting_for_user"

            cancelled = await workflow.cancel(evaluation_id)
            assert cancelled.status == "cancelled"
            assert cancelled.pending_interrupt is None

            async with session_factory() as session:
                evaluation = await session.get(EvaluationSession, evaluation_id)
                events = list(
                    (
                        await session.scalars(
                            select(EvaluationEvent)
                            .where(EvaluationEvent.evaluation_id == evaluation_id)
                            .order_by(EvaluationEvent.sequence_number)
                        )
                    ).all()
                )
                assert evaluation is not None and evaluation.status == "cancelled"
                assert events[-1].event_type == "workflow_cancelled"
                assert "workflow_completed" not in [
                    event.event_type for event in events
                ]
        finally:
            await engine.dispose()

    asyncio.run(exercise())
