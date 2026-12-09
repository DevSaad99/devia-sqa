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
    EvaluationSession,
    Finding,
    Idea,
    IdeaContext,
    IdeaVersion,
    Improvement,
    ImprovementDecision,
    RevisionDraft,
)
from app.main import app
from app.models.contracts import ModelResponse
from app.models.router import RouteOutcome, RouteStatus
from app.schemas.improvements import GeneratedImprovement, ImprovementGeneration
from app.services import improvements as improvement_service


def _setup(tmp_path: Path):
    database_url = str(
        URL.create(
            "sqlite+aiosqlite",
            database=str((tmp_path / "improvements.db").resolve()).replace("\\", "/"),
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


async def _seed(session: AsyncSession):
    idea = Idea(
        title="Neighborhood tool share",
        idea_type="service",
        current_draft={"description": "A shared tool service for nearby gardeners."},
    )
    session.add(idea)
    await session.flush()
    context = IdeaContext(idea_id=idea.id, fields_json={})
    version = IdeaVersion(
        idea_id=idea.id,
        version_number=1,
        kind="original",
        snapshot={
            "title": idea.title,
            "idea_type": idea.idea_type,
            "description": idea.current_draft["description"],
            "context": {},
        },
    )
    session.add_all([context, version])
    await session.flush()
    evaluation = EvaluationSession(
        idea_id=idea.id,
        version_id=version.id,
        graph_thread_id="improvements-seed-thread",
        draft_revision=1,
        idempotency_key="analysis-seed",
        input_fingerprint="c" * 64,
        status="completed",
        budget={},
    )
    session.add(evaluation)
    await session.flush()
    concern = Finding(
        evaluation_id=evaluation.id,
        finding_type="concern",
        title="Weekend access may be limited",
        explanation="Gardeners may not be able to collect tools on weekends.",
        provenance={
            "basis": "ai_assessment",
            "why_it_matters": "Weekend access may limit use.",
        },
        status="open",
    )
    opportunity = Finding(
        evaluation_id=evaluation.id,
        finding_type="strength",
        title="A local pilot can start small",
        explanation="A small neighborhood pilot can limit initial effort.",
        provenance={"basis": "ai_assessment", "source_ids": []},
        status="open",
    )
    session.add_all([concern, opportunity])
    await session.commit()
    return idea.id, version.id, evaluation.id, concern.id, opportunity.id


class FakeManager:
    def __init__(self, generation: ImprovementGeneration):
        self.generation = generation
        self.calls = 0
        self.tasks = []

    async def execute(self, task, request, **_kwargs):
        self.calls += 1
        self.tasks.append(task)
        return SimpleNamespace(
            outcome=RouteOutcome(
                status=RouteStatus.COMPLETED,
                response=ModelResponse(
                    provider_id="mock-provider",
                    model_id="mock-model",
                    content="validated",
                    structured_output=self.generation,
                ),
                pause_reason=None,
                attempts=(),
                session_dispatch_count=1,
            )
        )


def test_suggestions_decisions_revision_review_and_confirmation_are_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            (
                idea_id,
                base_version_id,
                _evaluation_id,
                concern_id,
                opportunity_id,
            ) = await _seed(session)
        manager = FakeManager(
            ImprovementGeneration(
                improvements=[
                    GeneratedImprovement(
                        finding_ids=[concern_id],
                        title="Offer weekend pickup windows",
                        proposed_change="Open a two-hour weekend tool pickup slot.",
                        expected_effect="Users can collect shared tools outside weekday hours.",
                        effort_estimate="One volunteer shift; estimate only.",
                        tradeoffs=["Requires volunteer coverage"],
                        assumptions=["Volunteers can cover a pilot slot"],
                    ),
                    GeneratedImprovement(
                        finding_ids=[opportunity_id],
                        title="Start with one neighborhood",
                        proposed_change="Limit the pilot to one nearby neighborhood.",
                        expected_effect="Keeps the first trial easier to coordinate.",
                    ),
                    GeneratedImprovement(
                        finding_ids=[concern_id],
                        title="Add evening drop-offs",
                        proposed_change="Offer evening drop-offs across the whole city.",
                        expected_effect="May improve access if travel coverage is available.",
                    ),
                ]
            )
        )
        monkeypatch.setattr(
            improvement_service, "build_llm_usage_manager", lambda _factory: manager
        )
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                generated = await client.post(
                    f"/api/v1/ideas/{idea_id}/improvements",
                    headers={"Idempotency-Key": "improve-run-1"},
                    json={"count": 6},
                )
                assert generated.status_code == 200, generated.text
                batch = generated.json()
                assert batch["status"] == "completed"
                assert batch["provider_id"] == "mock-provider"
                assert len(batch["improvements"]) == 3
                assert (
                    batch["improvements"][0]["provenance"]["model_id"] == "mock-model"
                )
                assert manager.calls == 1
                replay = await client.post(
                    f"/api/v1/ideas/{idea_id}/improvements",
                    headers={"Idempotency-Key": "improve-run-1"},
                    json={"count": 6},
                )
                assert replay.status_code == 200
                assert replay.json()["id"] == batch["id"]
                assert manager.calls == 1
                items = batch["improvements"]
                by_title = {item["title"]: item for item in items}

                accepted = await client.put(
                    f"/api/v1/improvements/{by_title['Offer weekend pickup windows']['id']}/decision",
                    json={"decision": "accepted", "expected_revision": 0},
                )
                assert accepted.status_code == 200, accepted.text
                edited = await client.put(
                    f"/api/v1/improvements/{by_title['Start with one neighborhood']['id']}/decision",
                    json={
                        "decision": "edited",
                        "edited_text": "Try one block first and collect feedback.",
                        "expected_revision": 0,
                    },
                )
                assert edited.status_code == 200, edited.text
                rejected = await client.put(
                    f"/api/v1/improvements/{by_title['Add evening drop-offs']['id']}/decision",
                    json={"decision": "rejected", "expected_revision": 0},
                )
                assert rejected.status_code == 200, rejected.text
                rejected_stale = await client.put(
                    f"/api/v1/improvements/{by_title['Offer weekend pickup windows']['id']}/decision",
                    json={"decision": "rejected", "expected_revision": 0},
                )
                assert rejected_stale.status_code == 409

                review = await client.post(
                    f"/api/v1/ideas/{idea_id}/revision-drafts",
                    headers={"Idempotency-Key": "revision-draft-1"},
                    json={
                        "base_version_id": base_version_id,
                        "decision_ids": [
                            accepted.json()["decision"]["id"],
                            edited.json()["decision"]["id"],
                        ],
                    },
                )
                assert review.status_code == 200, review.text
                draft = review.json()
                assert draft["status"] == "draft"
                assert len(draft["selected_decision_ids"]) == 2
                assert {change["decision"] for change in draft["changes"]} == {
                    "accepted",
                    "edited",
                }
                assert any(
                    "Try one block first" in change["proposed_change"]
                    for change in draft["changes"]
                )
                assert "Try one block first" in draft["after"]["description"]
                assert (
                    "Limit the pilot to one nearby neighborhood"
                    not in draft["after"]["description"]
                )
                assert "Offer evening drop-offs" not in draft["after"]["description"]
                replay_review = await client.post(
                    f"/api/v1/ideas/{idea_id}/revision-drafts",
                    headers={"Idempotency-Key": "revision-draft-1"},
                    json={
                        "base_version_id": base_version_id,
                        "decision_ids": [
                            accepted.json()["decision"]["id"],
                            edited.json()["decision"]["id"],
                        ],
                    },
                )
                assert replay_review.status_code == 200
                assert replay_review.json()["id"] == draft["id"]

                confirmed = await client.post(
                    f"/api/v1/revision-drafts/{draft['id']}/confirm",
                    headers={"Idempotency-Key": "confirm-revision-1"},
                )
                assert confirmed.status_code == 200, confirmed.text
                confirmation = confirmed.json()
                assert confirmation["version_number"] == 2
                assert confirmation["draft"]["status"] == "confirmed"
                replay_confirm = await client.post(
                    f"/api/v1/revision-drafts/{draft['id']}/confirm",
                    headers={"Idempotency-Key": "confirm-revision-replay"},
                )
                assert replay_confirm.status_code == 200
                assert (
                    replay_confirm.json()["confirmed_version_id"]
                    == confirmation["confirmed_version_id"]
                )

                async with sessions() as session:
                    versions = list(
                        (
                            await session.scalars(
                                select(IdeaVersion)
                                .where(IdeaVersion.idea_id == idea_id)
                                .order_by(IdeaVersion.version_number)
                            )
                        ).all()
                    )
                    idea = await session.get(Idea, idea_id)
                    saved_decisions = list(
                        (await session.scalars(select(ImprovementDecision))).all()
                    )
                    saved_drafts = list(
                        (await session.scalars(select(RevisionDraft))).all()
                    )
                    assert len(versions) == 2
                    assert versions[0].kind == "original"
                    assert (
                        versions[0].snapshot["description"]
                        == "A shared tool service for nearby gardeners."
                    )
                    assert versions[1].kind == "confirmed"
                    assert "Try one block first" in versions[1].snapshot["description"]
                    assert (
                        idea is not None
                        and idea.current_draft["description"]
                        == "A shared tool service for nearby gardeners."
                    )
                    assert len(saved_decisions) == 3
                    assert len(saved_drafts) == 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_generation_waits_without_provider_and_rejects_unlinked_finding_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            (
                idea_id,
                _base_version_id,
                _evaluation_id,
                concern_id,
                _opportunity_id,
            ) = await _seed(session)
        paused = SimpleNamespace(
            outcome=RouteOutcome(RouteStatus.PAUSED, None, None, (), 0)
        )

        class NoProvider:
            async def execute(self, *_args, **_kwargs):
                return paused

        monkeypatch.setattr(
            improvement_service,
            "build_llm_usage_manager",
            lambda _factory: NoProvider(),
        )
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                waiting = await client.post(
                    f"/api/v1/ideas/{idea_id}/improvements",
                    headers={"Idempotency-Key": "improve-paused"},
                    json={"count": 3},
                )
                assert waiting.status_code == 200
                assert waiting.json()["status"] == "waiting_for_provider"
                assert waiting.json()["improvements"] == []

                invalid = ImprovementGeneration(
                    improvements=[
                        GeneratedImprovement(
                            finding_ids=["unrelated-finding"],
                            title="Unlinked proposal",
                            proposed_change="Do something else.",
                            expected_effect="No verified effect.",
                        )
                    ]
                )

                class InvalidManager:
                    async def execute(self, *_args, **_kwargs):
                        return SimpleNamespace(
                            outcome=RouteOutcome(
                                RouteStatus.COMPLETED,
                                ModelResponse(
                                    "mock-provider",
                                    "mock-model",
                                    "ok",
                                    structured_output=invalid,
                                ),
                                None,
                                (),
                                1,
                            )
                        )

                monkeypatch.setattr(
                    improvement_service,
                    "build_llm_usage_manager",
                    lambda _factory: InvalidManager(),
                )
                failed = await client.post(
                    f"/api/v1/ideas/{idea_id}/improvements",
                    headers={"Idempotency-Key": "improve-invalid"},
                    json={"count": 3},
                )
                assert failed.status_code == 200
                assert failed.json()["status"] == "failed"
                assert failed.json()["improvements"] == []
                async with sessions() as session:
                    assert await session.scalar(select(Improvement.id)) is None
                    finding = await session.get(Finding, concern_id)
                    assert finding is not None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())
