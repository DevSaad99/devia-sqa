"""Persisted activity replay, usage, and checkpoint action API tests."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.db.database import create_domain_engine, get_session
from app.db.models.domain import (
    EvaluationEvent,
    EvaluationSession,
    Idea,
    IdeaVersion,
    LlmCall,
    LlmOperation,
    NodeRun,
    SessionDispatchCounter,
    ToolCall,
)
from app.main import app


def _setup(tmp_path: Path):
    database_url = str(
        URL.create(
            "sqlite+aiosqlite",
            database=str((tmp_path / "activity.db").resolve()).replace("\\", "/"),
        )
    )
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")
    engine = create_domain_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    return engine, sessions


async def _seed(session: AsyncSession) -> tuple[str, str]:
    idea = Idea(title="Activity test", current_draft={"description": "A test idea."})
    session.add(idea)
    await session.flush()
    version = IdeaVersion(
        idea_id=idea.id,
        version_number=1,
        kind="original",
        snapshot={"title": idea.title, "description": "A test idea."},
    )
    session.add(version)
    await session.flush()
    evaluation = EvaluationSession(
        idea_id=idea.id,
        version_id=version.id,
        graph_thread_id="activity-test-thread",
        draft_revision=1,
        idempotency_key="activity-test",
        input_fingerprint="f" * 64,
        status="waiting_for_user",
        budget={"model_dispatches_limit": 5, "searches_remaining": 2},
    )
    session.add(evaluation)
    await session.flush()
    session.add_all(
        [
            EvaluationEvent(
                evaluation_id=evaluation.id,
                sequence_number=1,
                event_type="analysis_started",
                summary={"node": "analysis", "api_key": "must-not-leak"},
            ),
            EvaluationEvent(
                evaluation_id=evaluation.id,
                sequence_number=2,
                event_type="analysis_waiting_for_provider",
                summary={"pause_reason": "provider_unavailable"},
            ),
            NodeRun(
                evaluation_id=evaluation.id,
                node_key="human_review",
                status="running",
                summary={},
            ),
            LlmOperation(
                session_key=evaluation.id,
                idempotency_key="analysis-call",
                input_hash="a" * 64,
                status="completed",
                result_snapshot={},
            ),
        ]
    )
    await session.flush()
    operation = await session.scalar(
        select(LlmOperation).where(LlmOperation.session_key == evaluation.id)
    )
    session.add_all(
        [
            LlmCall(
                operation_id=operation.id,
                attempt_number=1,
                provider="provider-a",
                model="model-a",
                account_group="account-a",
                outcome="failed",
                error_kind="rate_limited",
                latency_ms=80,
                usage={},
            ),
            LlmCall(
                operation_id=operation.id,
                attempt_number=2,
                provider="provider-b",
                model="model-b",
                account_group="account-b",
                outcome="succeeded",
                latency_ms=120,
                usage={"input_tokens": 100, "output_tokens": 40},
            ),
            ToolCall(
                evaluation_id=evaluation.id,
                tool_name="tavily.search",
                outcome="succeeded",
                latency_ms=200,
                limits={"max_searches": 3, "max_results": 10},
            ),
            ToolCall(
                evaluation_id=evaluation.id,
                tool_name="tavily.extract",
                outcome="partial",
                latency_ms=300,
                limits={"max_pages": 5, "actual_pages": 2},
            ),
            SessionDispatchCounter(session_key=evaluation.id, dispatch_count=2),
        ]
    )
    await session.commit()
    return evaluation.id, idea.id


def test_activity_replays_events_and_summarizes_actual_calls(tmp_path: Path):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            evaluation_id, _idea_id = await _seed(session)
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                status = await client.get(f"/api/v1/evaluations/{evaluation_id}")
                assert status.status_code == 200
                assert status.json()["status"] == "waiting_for_user"
                assert status.json()["current_node"] == "human_review"
                assert status.json()["dispatch_count"] == 2

                first = await client.get(
                    f"/api/v1/evaluations/{evaluation_id}/events?limit=1"
                )
                assert first.status_code == 200
                assert [item["sequence_number"] for item in first.json()["events"]] == [
                    1
                ]
                assert "api_key" not in first.text
                second = await client.get(
                    f"/api/v1/evaluations/{evaluation_id}/events?after={first.json()['next_after']}"
                )
                assert [
                    item["sequence_number"] for item in second.json()["events"]
                ] == [2]

                usage = await client.get(f"/api/v1/evaluations/{evaluation_id}/usage")
                assert usage.status_code == 200
                body = usage.json()
                assert body["dispatch_count"] == 2
                assert body["input_tokens"] == 100
                assert body["output_tokens"] == 40
                assert body["search_calls"] == 1
                assert body["extraction_calls"] == 1
                assert [call["provider"] for call in body["model_calls"]] == [
                    "provider-a",
                    "provider-b",
                ]
                assert body["model_calls"][0]["error_kind"] == "rate_limited"
                assert body["tool_calls"][1]["outcome"] == "partial"
                repeated = await client.get(
                    f"/api/v1/evaluations/{evaluation_id}/events?after=2"
                )
                assert repeated.json()["events"] == []
                assert repeated.json()["next_after"] == 2
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_resume_endpoint_uses_saved_checkpoint_and_never_starts_new_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            evaluation_id, _idea_id = await _seed(session)
        calls: list[tuple[str, str]] = []

        class FakeWorkflow:
            async def resume(self, selected_id: str, action: str):
                calls.append((selected_id, action))
                return SimpleNamespace(
                    model_dump=lambda: {
                        "evaluation_id": selected_id,
                        "thread_id": "saved-thread",
                        "status": "cancelled" if action == "cancel" else "resumed",
                        "completed_nodes": ["analysis"],
                        "work_result": None,
                        "pending_interrupt": None,
                    }
                )

        monkeypatch.setattr("app.api.v1.activity.DurableWorkflow", FakeWorkflow)
        monkeypatch.setattr("app.api.v1.activity.SessionFactory", sessions)
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    f"/api/v1/evaluations/{evaluation_id}/resume"
                )
                assert response.status_code == 200
                assert response.json()["status"] == "resumed"
                cancelled = await client.post(
                    f"/api/v1/evaluations/{evaluation_id}/cancel"
                )
                assert cancelled.status_code == 200
                assert cancelled.json()["status"] == "cancelled"
                assert calls == [
                    (evaluation_id, "continue"),
                    (evaluation_id, "cancel"),
                ]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())
