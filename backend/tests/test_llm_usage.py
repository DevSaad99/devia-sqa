from __future__ import annotations

import asyncio
import sqlite3
from collections import deque
from collections.abc import Awaitable, Callable
from functools import wraps
from pathlib import Path

import pytest
from alembic.config import Config
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.db.database import create_domain_engine
from app.db.models.domain import Artifact, LlmCall, LlmOperation, SessionDispatchCounter
from app.models.contracts import (
    Capability,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelUsage,
    ProviderErrorKind,
    ProviderFailure,
)
from app.models.registry import EligibleTask
from app.models.router import PauseReason, RouteCandidate, RouterPolicy, RouteStatus
from app.services.llm_usage import LLMUsageConflict, LLMUsageManager


def async_test[T](function: Callable[..., Awaitable[T]]) -> Callable[..., T]:
    @wraps(function)
    def run(*args: object, **kwargs: object) -> T:
        return asyncio.run(function(*args, **kwargs))

    return run


class Answer(BaseModel):
    answer: str


class Result(BaseModel):
    result: str


class FakeAdapter:
    def __init__(
        self,
        provider_id: str,
        model_id: str,
        outcomes: list[ModelResponse | ProviderFailure],
    ) -> None:
        self.provider_id = provider_id
        self.model_id = model_id
        self.outcomes = deque(outcomes)
        self.calls = 0

    async def complete(self, _: ModelRequest) -> ModelResponse:
        self.calls += 1
        result = self.outcomes.popleft()
        if isinstance(result, ProviderFailure):
            raise result
        return result


def response(provider: str, model: str, content: str) -> ModelResponse:
    return ModelResponse(
        provider_id=provider,
        model_id=model,
        content=content,
        usage=ModelUsage(input_tokens=12, output_tokens=5),
    )


def candidate(provider: str, model: str, priority: int) -> RouteCandidate:
    return RouteCandidate(
        provider_id=provider,
        model_id=model,
        protocol="openai_compatible",
        account_group=f"{provider}-account",
        priority=priority,
        enabled=True,
        key_present=True,
        capabilities=frozenset({Capability.CHAT, Capability.JSON_SCHEMA}),
        eligible_tasks=frozenset({EligibleTask.ANALYSIS}),
    )


def database(tmp_path: Path) -> tuple[async_sessionmaker[AsyncSession], object]:
    database_path = tmp_path / "llm-usage.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = str(
        URL.create(
            "sqlite+aiosqlite", database=str(database_path.resolve()).replace("\\", "/")
        )
    )
    command.upgrade(config, "head")
    engine = create_domain_engine(
        str(
            URL.create(
                "sqlite+aiosqlite",
                database=str(database_path.resolve()).replace("\\", "/"),
            )
        )
    )
    return async_sessionmaker(engine, expire_on_commit=False), engine


def test_phase8_migration_keeps_existing_llm_audit_rows(tmp_path: Path) -> None:
    database_path = tmp_path / "legacy-llm-calls.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = str(
        URL.create(
            "sqlite+aiosqlite", database=str(database_path.resolve()).replace("\\", "/")
        )
    )
    command.upgrade(config, "ff374fc1c50a")
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO llm_calls (id, provider, model, account_group, outcome, usage, created_at) "
            "VALUES ('existing-call', 'existing-provider', 'existing-model', 'existing-account', "
            "'succeeded', '{}', CURRENT_TIMESTAMP)"
        )

    command.upgrade(config, "head")

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT provider, model, outcome, operation_id FROM llm_calls WHERE id='existing-call'"
        ).fetchone()
    assert row == ("existing-provider", "existing-model", "succeeded", None)


def make_request(
    text: str, output_model: type[BaseModel] | None = None
) -> ModelRequest:
    caps = {Capability.CHAT}
    if output_model is not None:
        caps.add(Capability.JSON_SCHEMA)
    return ModelRequest(
        messages=[ModelMessage(role="user", content=text)],
        required_capabilities=frozenset(caps),
        output_model=output_model,
    )


@async_test
async def test_idempotency_exact_cache_and_provenance(tmp_path: Path) -> None:
    session_factory, engine = database(tmp_path)
    only = candidate("provider-a", "model-a", 1)
    adapter = FakeAdapter(
        "provider-a",
        "model-a",
        [response("provider-a", "model-a", '{"answer":"cached"}')],
    )
    manager = LLMUsageManager(
        session_factory,
        [only],
        {only.candidate_id: adapter},
        policy=RouterPolicy(),
        cache_enabled=True,
    )
    request = make_request("exact input", Answer)
    try:
        first = await manager.execute(
            EligibleTask.ANALYSIS,
            request,
            session_key="session-one",
            idempotency_key="request-one",
            prompt_version="analysis-v1",
            schema_version="answer-v1",
        )
        replay = await manager.execute(
            EligibleTask.ANALYSIS,
            request,
            session_key="session-one",
            idempotency_key="request-one",
            prompt_version="analysis-v1",
            schema_version="answer-v1",
        )
        exact_cache_hit = await manager.execute(
            EligibleTask.ANALYSIS,
            request,
            session_key="session-one",
            idempotency_key="request-two",
            prompt_version="analysis-v1",
            schema_version="answer-v1",
        )

        assert first.outcome.status == RouteStatus.COMPLETED
        assert first.outcome.response is not None
        assert first.outcome.response.provider_id == "provider-a"
        assert first.outcome.response.account_group == "provider-a-account"
        assert first.outcome.response.structured_output == Answer(answer="cached")
        assert replay.idempotent_replay is True
        assert exact_cache_hit.cache_hit is True
        assert exact_cache_hit.outcome.response == first.outcome.response
        assert adapter.calls == 1

        async with session_factory() as session:
            calls = await session.scalar(select(func.count(LlmCall.id)))
            artifacts = await session.scalar(select(func.count(Artifact.id)))
            operations = await session.scalar(select(func.count(LlmOperation.id)))
            row = await session.scalar(select(LlmCall))
            assert calls == 1
            assert artifacts == 1
            assert operations == 2
            assert row is not None and row.outcome == "succeeded"
            assert row.provider == "provider-a"
            assert row.model == "model-a"
            assert row.usage == {"input_tokens": 12, "output_tokens": 5}
    finally:
        await engine.dispose()


@async_test
async def test_changed_input_or_schema_misses_exact_cache(tmp_path: Path) -> None:
    session_factory, engine = database(tmp_path)
    only = candidate("provider-a", "model-a", 1)
    adapter = FakeAdapter(
        "provider-a",
        "model-a",
        [
            response("provider-a", "model-a", '{"answer":"one"}'),
            response("provider-a", "model-a", '{"answer":"two"}'),
            response("provider-a", "model-a", '{"result":"three"}'),
        ],
    )
    manager = LLMUsageManager(session_factory, [only], {only.candidate_id: adapter})
    try:
        first = await manager.execute(
            EligibleTask.ANALYSIS,
            make_request("input one", Answer),
            session_key="session-cache",
            idempotency_key="first",
        )
        changed_input = await manager.execute(
            EligibleTask.ANALYSIS,
            make_request("input two", Answer),
            session_key="session-cache",
            idempotency_key="second",
        )
        changed_schema = await manager.execute(
            EligibleTask.ANALYSIS,
            make_request("input one", Result),
            session_key="session-cache",
            idempotency_key="third",
        )

        assert (
            len(
                {
                    first.input_fingerprint,
                    changed_input.input_fingerprint,
                    changed_schema.input_fingerprint,
                }
            )
            == 3
        )
        assert not changed_input.cache_hit and not changed_schema.cache_hit
        assert adapter.calls == 3
    finally:
        await engine.dispose()


@async_test
async def test_schema_invalid_output_falls_back_records_each_attempt_and_actual_producer(
    tmp_path: Path,
) -> None:
    session_factory, engine = database(tmp_path)
    first, second = (
        candidate("provider-a", "model-a", 1),
        candidate("provider-b", "model-b", 2),
    )
    adapter_a = FakeAdapter(
        "provider-a", "model-a", [response("provider-a", "model-a", '{"wrong":1}')]
    )
    adapter_b = FakeAdapter(
        "provider-b",
        "model-b",
        [response("provider-b", "model-b", '{"answer":"valid"}')],
    )
    manager = LLMUsageManager(
        session_factory,
        [first, second],
        {first.candidate_id: adapter_a, second.candidate_id: adapter_b},
        cache_enabled=True,
    )
    try:
        result = await manager.execute(
            EligibleTask.ANALYSIS,
            make_request("validate me", Answer),
            session_key="fallback-session",
            idempotency_key="fallback-op",
        )

        assert result.outcome.status == RouteStatus.COMPLETED
        assert result.outcome.response is not None
        assert result.outcome.response.provider_id == "provider-b"
        assert result.outcome.response.model_id == "model-b"
        assert result.outcome.response.account_group == "provider-b-account"
        assert result.outcome.session_dispatch_count == 2
        assert [item.error_kind for item in result.outcome.attempts] == [
            ProviderErrorKind.INVALID_OUTPUT,
            None,
        ]
        async with session_factory() as session:
            calls = list(
                (
                    await session.scalars(
                        select(LlmCall).order_by(LlmCall.attempt_number)
                    )
                ).all()
            )
            assert [
                (call.provider, call.model, call.outcome, call.error_kind)
                for call in calls
            ] == [
                ("provider-a", "model-a", "failed", "invalid_output"),
                ("provider-b", "model-b", "succeeded", None),
            ]
            artifact = await session.scalar(select(Artifact))
            assert artifact is not None
            assert (
                artifact.payload["outcome"]["response"]["provider_id"] == "provider-b"
            )
            assert (
                artifact.payload["outcome"]["response"]["account_group"]
                == "provider-b-account"
            )
    finally:
        await engine.dispose()


@async_test
async def test_database_session_budget_blocks_new_dispatches(tmp_path: Path) -> None:
    session_factory, engine = database(tmp_path)
    only = candidate("provider-a", "model-a", 1)
    adapter = FakeAdapter(
        "provider-a",
        "model-a",
        [
            response("provider-a", "model-a", "first"),
            response("provider-a", "model-a", "should not run"),
        ],
    )
    manager = LLMUsageManager(
        session_factory,
        [only],
        {only.candidate_id: adapter},
        policy=RouterPolicy(max_dispatches_per_session=1),
        cache_enabled=False,
    )
    try:
        first = await manager.execute(
            EligibleTask.ANALYSIS,
            make_request("session call one"),
            session_key="limited-session",
            idempotency_key="limit-one",
        )
        second = await manager.execute(
            EligibleTask.ANALYSIS,
            make_request("session call two"),
            session_key="limited-session",
            idempotency_key="limit-two",
        )
        assert first.outcome.status == RouteStatus.COMPLETED
        assert second.outcome.status == RouteStatus.PAUSED
        assert second.outcome.pause_reason == PauseReason.SESSION_BUDGET_EXHAUSTED
        assert second.outcome.attempts == ()
        assert adapter.calls == 1
        async with session_factory() as session:
            counter = await session.get(SessionDispatchCounter, "limited-session")
            assert counter is not None and counter.dispatch_count == 1
    finally:
        await engine.dispose()


@async_test
async def test_reused_idempotency_key_with_different_input_conflicts(
    tmp_path: Path,
) -> None:
    session_factory, engine = database(tmp_path)
    only = candidate("provider-a", "model-a", 1)
    adapter = FakeAdapter(
        "provider-a", "model-a", [response("provider-a", "model-a", "ok")]
    )
    manager = LLMUsageManager(session_factory, [only], {only.candidate_id: adapter})
    try:
        await manager.execute(
            EligibleTask.ANALYSIS,
            make_request("original"),
            session_key="conflict-session",
            idempotency_key="same-key",
        )
        with pytest.raises(LLMUsageConflict):
            await manager.execute(
                EligibleTask.ANALYSIS,
                make_request("changed"),
                session_key="conflict-session",
                idempotency_key="same-key",
            )
        assert adapter.calls == 1
    finally:
        await engine.dispose()
