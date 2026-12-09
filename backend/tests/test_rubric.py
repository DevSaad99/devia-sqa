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
    RubricRun,
    RubricScore,
    ValidationStep,
)
from app.main import app
from app.models.contracts import ModelResponse
from app.models.router import RouteOutcome, RouteStatus
from app.schemas.rubric import (
    CriterionAssessment,
    ValidationAction,
    VersionAssessment,
)
from app.services import rubric as rubric_service


def _setup(tmp_path: Path):
    database_url = str(
        URL.create(
            "sqlite+aiosqlite",
            database=str((tmp_path / "rubric.db").resolve()).replace("\\", "/"),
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


async def _seed(session: AsyncSession, *, enough_context: bool = True):
    idea = Idea(
        title="Community garden tool share",
        idea_type="service",
        current_draft={
            "description": "A shared library of tools for nearby gardeners."
        },
    )
    session.add(idea)
    await session.flush()
    fields = (
        {
            "customer": {"value": "Nearby gardeners", "certainty": "known"},
            "goal": {"value": "Reduce tool costs", "certainty": "known"},
        }
        if enough_context
        else {}
    )
    session.add(IdeaContext(idea_id=idea.id, fields_json=fields))
    original = IdeaVersion(
        idea_id=idea.id,
        version_number=1,
        kind="original",
        snapshot={
            "title": idea.title,
            "idea_type": idea.idea_type,
            "description": idea.current_draft["description"],
            "context": fields,
        },
    )
    session.add(original)
    await session.flush()
    evaluation = EvaluationSession(
        idea_id=idea.id,
        version_id=original.id,
        graph_thread_id="rubric-seed-thread",
        draft_revision=1,
        idempotency_key="analysis-seed",
        input_fingerprint="d" * 64,
        status="completed",
        budget={},
    )
    session.add(evaluation)
    await session.flush()
    finding = Finding(
        evaluation_id=evaluation.id,
        finding_type="assumption",
        title="Gardeners will use shared tools",
        explanation="Nearby gardeners may use a shared tool library.",
        provenance={
            "basis": "assumption",
            "why_it_matters": "Use affects repeat demand.",
        },
        status="open",
    )
    session.add(finding)
    await session.flush()
    confirmed = IdeaVersion(
        idea_id=idea.id,
        version_number=2,
        parent_version_id=original.id,
        kind="confirmed",
        snapshot={
            "title": idea.title,
            "idea_type": idea.idea_type,
            "description": idea.current_draft["description"]
            + " Planned weekend pickup.",
            "context": fields,
        },
    )
    session.add(confirmed)
    await session.commit()
    return idea.id, evaluation.id, original.id, confirmed.id


def _assessment(
    *, enough_context: bool = True, bad_evidence: bool = False
) -> VersionAssessment:
    criteria = [
        CriterionAssessment(
            criterion="customer_clarity",
            score=4,
            explanation="A user group is named.",
            evidence_refs=["invalid-source"] if bad_evidence else [],
            what_improves="Describe the user setting more precisely.",
        ),
        CriterionAssessment(
            criterion="differentiation",
            score=3,
            explanation="Alternatives are not fully compared.",
            what_improves="Compare one local alternative.",
        ),
        CriterionAssessment(
            criterion="feasibility",
            score=4,
            explanation="A small trial is feasible.",
            what_improves="Name available volunteer capacity.",
        ),
        CriterionAssessment(
            criterion="budget_fit",
            score=None,
            explanation="Not enough information to assess costs.",
            what_improves="Add a budget range.",
        ),
        CriterionAssessment(
            criterion="evidence_strength",
            score=2,
            explanation="No research is linked yet.",
            what_improves="Gather local evidence.",
        ),
    ]
    actions = (
        [
            ValidationAction(
                assumption="Nearby gardeners will borrow shared tools.",
                low_cost_test="Ask five gardeners which tools they would borrow.",
                expected_observation="Record named tools and likely borrowing frequency.",
                next_decision="If at least three name a tool, trial those tools first.",
            ),
            ValidationAction(
                assumption="A weekend pickup window is practical.",
                low_cost_test="Offer one scheduled pickup window to a small group.",
                expected_observation="Count completed pickups and missed appointments.",
                next_decision="Keep or change the window based on pickup completion.",
            ),
        ]
        if enough_context
        else []
    )
    return VersionAssessment(criteria=criteria, validation_actions=actions)


class FakeManager:
    def __init__(self, assessment: VersionAssessment):
        self.assessment = assessment
        self.calls = 0
        self.versions = []

    async def execute(self, _task, request, **_kwargs):
        self.calls += 1
        self.versions.append(request.messages[-1].content)
        return SimpleNamespace(
            outcome=RouteOutcome(
                status=RouteStatus.COMPLETED,
                response=ModelResponse(
                    provider_id="mock-provider",
                    model_id="mock-score-model",
                    content="validated",
                    structured_output=self.assessment,
                ),
                pause_reason=None,
                attempts=(),
                session_dispatch_count=self.calls,
            )
        )


def test_same_rubric_scores_original_and_confirmed_and_returns_two_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            idea_id, _evaluation_id, original_id, confirmed_id = await _seed(session)
        manager = FakeManager(_assessment())
        monkeypatch.setattr(
            rubric_service, "build_llm_usage_manager", lambda _factory: manager
        )
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    f"/api/v1/ideas/{idea_id}/rubric",
                    headers={"Idempotency-Key": "rubric-run-1"},
                )
                assert response.status_code == 200, response.text
                body = response.json()
                assert body["status"] == "completed"
                assert body["formula_version"] == "readiness-mean-v1"
                assert "not a probability of success" in body["formula_description"]
                assert {score["version_id"] for score in body["scores"]} == {
                    original_id,
                    confirmed_id,
                }
                for score in body["scores"]:
                    assert {
                        criterion["criterion"] for criterion in score["criteria"]
                    } == {
                        "customer_clarity",
                        "differentiation",
                        "feasibility",
                        "budget_fit",
                        "evidence_strength",
                    }
                    assert score["formula_version"] == "readiness-mean-v1"
                    assert score["total_score"] == 3.25
                    assert len(score["validation_actions"]) == 2
                    assert score["provider_id"] == "mock-provider"
                assert manager.calls == 2
                replay = await client.post(
                    f"/api/v1/ideas/{idea_id}/rubric",
                    headers={"Idempotency-Key": "rubric-run-1"},
                )
                assert replay.status_code == 200
                assert replay.json()["run_id"] == body["run_id"]
                assert manager.calls == 2
                loaded = await client.get(f"/api/v1/ideas/{idea_id}/rubric")
                assert loaded.json() == replay.json()
                async with sessions() as session:
                    scores = list((await session.scalars(select(RubricScore))).all())
                    actions = list(
                        (await session.scalars(select(ValidationStep))).all()
                    )
                    assert len(scores) == 2
                    assert len(actions) == 4
                    assert all(score.input_fingerprint for score in scores)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_not_enough_context_keeps_ratings_but_does_not_invent_validation_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            idea_id, _evaluation_id, _original_id, _confirmed_id = await _seed(
                session, enough_context=False
            )
        manager = FakeManager(_assessment(enough_context=False))
        monkeypatch.setattr(
            rubric_service, "build_llm_usage_manager", lambda _factory: manager
        )
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    f"/api/v1/ideas/{idea_id}/rubric",
                    headers={"Idempotency-Key": "rubric-insufficient"},
                )
                assert response.status_code == 200
                body = response.json()
                assert body["status"] == "completed"
                assert all(score["total_score"] == 3.25 for score in body["scores"])
                assert all(
                    score["validation_actions"] == [] for score in body["scores"]
                )
                assert all(
                    "not enough context" in " ".join(score["limitations"]).lower()
                    for score in body["scores"]
                )
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_invalid_evidence_reference_is_not_persisted_and_provider_pause_is_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            idea_id, _evaluation_id, _original_id, _confirmed_id = await _seed(session)
        invalid_manager = FakeManager(_assessment(bad_evidence=True))
        monkeypatch.setattr(
            rubric_service, "build_llm_usage_manager", lambda _factory: invalid_manager
        )
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                failed = await client.post(
                    f"/api/v1/ideas/{idea_id}/rubric",
                    headers={"Idempotency-Key": "rubric-invalid-evidence"},
                )
                assert failed.status_code == 200
                assert failed.json()["status"] == "failed"
                assert failed.json()["scores"] == []

                class PausedManager:
                    async def execute(self, *_args, **_kwargs):
                        return SimpleNamespace(
                            outcome=RouteOutcome(RouteStatus.PAUSED, None, None, (), 0)
                        )

                monkeypatch.setattr(
                    rubric_service,
                    "build_llm_usage_manager",
                    lambda _factory: PausedManager(),
                )
                paused = await client.post(
                    f"/api/v1/ideas/{idea_id}/rubric",
                    headers={"Idempotency-Key": "rubric-no-provider"},
                )
                assert paused.status_code == 200
                assert paused.json()["status"] == "waiting_for_provider"
                assert paused.json()["scores"] == []
                async with sessions() as session:
                    assert await session.scalar(select(RubricScore.id)) is None
                    assert await session.scalar(select(RubricRun.id)) is not None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())
