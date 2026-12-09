import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.db.database import create_domain_engine, get_session
from app.db.models.domain import (
    ClaimEvidence,
    DebateMessage,
    EvaluationSession,
    Finding,
    FindingRevision,
    Idea,
    IdeaVersion,
    ResearchQuery,
    Source,
    SourceSnapshot,
)
from app.main import app


def _setup(tmp_path: Path):
    database_url = str(
        URL.create(
            "sqlite+aiosqlite",
            database=str((tmp_path / "debates.db").resolve()).replace("\\", "/"),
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


async def _seed(session: AsyncSession, support_status: str = "contradicting"):
    idea = Idea(
        title="Community tool library",
        current_draft={"description": "A local service."},
    )
    session.add(idea)
    await session.flush()
    version = IdeaVersion(
        idea_id=idea.id,
        version_number=1,
        kind="original",
        snapshot={"title": idea.title},
    )
    session.add(version)
    await session.flush()
    evaluation = EvaluationSession(
        idea_id=idea.id,
        version_id=version.id,
        graph_thread_id="debate-seed-thread",
        draft_revision=1,
        idempotency_key="analysis-seed",
        input_fingerprint="a" * 64,
        status="completed",
        budget={},
    )
    session.add(evaluation)
    await session.flush()
    finding = Finding(
        evaluation_id=evaluation.id,
        finding_type="concern",
        title="Weekend tool access may be limited",
        explanation="Local gardeners may not be able to rent tools during weekends.",
        impact="medium",
        confidence=0.7,
        provenance={
            "basis": "ai_assessment",
            "why_it_matters": "Weekend access may affect adoption.",
        },
        status="open",
    )
    unrelated = Finding(
        evaluation_id=evaluation.id,
        finding_type="risk",
        title="Transport costs may be high",
        explanation="Transport costs could reduce the service margin.",
        provenance={"basis": "assumption"},
        status="open",
    )
    session.add_all([finding, unrelated])
    await session.flush()
    query = ResearchQuery(
        evaluation_id=evaluation.id,
        query_text="weekend tool rental",
        provider="test",
        status="completed",
        metadata_json={},
    )
    session.add(query)
    source = Source(
        canonical_url="https://example.org/tools",
        title="Weekend tool rentals",
        domain="example.org",
        metadata_json={},
    )
    session.add(source)
    await session.flush()
    snapshot = SourceSnapshot(
        source_id=source.id,
        research_query_id=query.id,
        original_url=source.canonical_url,
        title=source.title,
        provider="test",
        extraction_status="extracted",
        excerpt_text="Weekend tool rentals are available from the local service.",
        content_sha256="b" * 64,
    )
    session.add(snapshot)
    await session.flush()
    session.add(
        ClaimEvidence(
            finding_id=finding.id,
            snapshot_id=snapshot.id,
            excerpt=snapshot.excerpt_text,
            support_status=support_status,
        )
    )
    await session.commit()
    return idea.id, finding.id, unrelated.id, snapshot.id


def test_discussion_answers_why_and_keeps_changes_scoped_to_one_finding(tmp_path: Path):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            _idea_id, finding_id, unrelated_id, _snapshot_id = await _seed(session)
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get(f"/api/v1/findings/{finding_id}/debate")
                assert response.status_code == 200
                assert response.json()["finding"]["revision_number"] == 1
                reply = await client.post(
                    f"/api/v1/findings/{finding_id}/debate",
                    headers={"Idempotency-Key": "debate-why"},
                    json={"intent": "why", "content": "Why was this concern raised?"},
                )
                assert reply.status_code == 200
                body = reply.json()
                assert body["finding"]["status"] == "open"
                assert (
                    "Weekend access may affect adoption"
                    in body["messages"][-1]["content"]
                )
                assert (
                    "private reasoning" not in body["messages"][-1]["content"].lower()
                )
                async with sessions() as session:
                    unrelated = await session.get(Finding, unrelated_id)
                    assert unrelated is not None and unrelated.status == "open"
                    assert await session.scalar(select(FindingRevision.id)) is None
                    assert await session.scalar(select(DebateMessage.id)) is not None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_linked_discussion_evidence_only_changes_status_with_explicit_update(
    tmp_path: Path,
):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            _idea_id, finding_id, unrelated_id, snapshot_id = await _seed(session)
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                saved = await client.post(
                    f"/api/v1/findings/{finding_id}/debate",
                    headers={"Idempotency-Key": "debate-context"},
                    json={
                        "intent": "context",
                        "content": "The source lists weekend access.",
                        "evidence_refs": [snapshot_id],
                    },
                )
                assert saved.status_code == 200
                body = saved.json()
                assert body["finding"]["status"] == "open"
                assert body["messages"][-1]["evidence_refs"] == [snapshot_id]
                assert (
                    body["available_evidence"][0]["support_status"] == "contradicting"
                )
                async with sessions() as session:
                    unrelated = await session.get(Finding, unrelated_id)
                    assert unrelated is not None and unrelated.status == "open"
                    assert await session.scalar(select(FindingRevision.id)) is None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_status_update_is_versioned_audited_and_idempotent(tmp_path: Path):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            _idea_id, finding_id, unrelated_id, snapshot_id = await _seed(session)
        payload = {
            "intent": "context",
            "content": "This published source contradicts the limited weekend access concern.",
            "evidence_refs": [snapshot_id],
            "proposed_status": "dismissed",
            "rationale": "The linked source confirms that weekend access is publicly available.",
            "expected_revision": 1,
        }
        headers = {"Idempotency-Key": "status-update-1"}
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    f"/api/v1/findings/{finding_id}/debate",
                    headers=headers,
                    json=payload,
                )
                assert response.status_code == 200, response.text
                body = response.json()
                assert body["finding"]["status"] == "dismissed"
                assert body["finding"]["revision_number"] == 2
                assert len(body["history"]) == 1
                assert body["history"][0]["provenance"]["basis"] == "user_provided"
                assert body["history"][0]["source_refs"] == [snapshot_id]
                replay = await client.post(
                    f"/api/v1/findings/{finding_id}/debate",
                    headers=headers,
                    json=payload,
                )
                assert replay.status_code == 200
                replay_body = replay.json()
                assert [item["id"] for item in replay_body["messages"]] == [
                    item["id"] for item in body["messages"]
                ]
                assert replay_body["history"] == body["history"]
                conflict = await client.post(
                    f"/api/v1/findings/{finding_id}/debate",
                    headers=headers,
                    json={**payload, "content": "Changed payload with the same key."},
                )
                assert conflict.status_code == 409
                stale = await client.post(
                    f"/api/v1/findings/{finding_id}/debate",
                    headers={"Idempotency-Key": "status-update-stale"},
                    json={**payload, "proposed_status": "addressed"},
                )
                assert stale.status_code == 409
                async with sessions() as session:
                    unrelated = await session.get(Finding, unrelated_id)
                    assert unrelated is not None and unrelated.status == "open"
                    history = list(
                        (await session.scalars(select(FindingRevision))).all()
                    )
                    assert len(history) == 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())


def test_status_update_rejects_unlinked_or_candidate_evidence(tmp_path: Path):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            _idea_id, finding_id, _unrelated_id, snapshot_id = await _seed(
                session, "candidate"
            )
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                payload = {
                    "intent": "context",
                    "content": "This source might provide additional details about the finding.",
                    "evidence_refs": [snapshot_id],
                    "proposed_status": "dismissed",
                    "rationale": "The source supports changing this finding status.",
                    "expected_revision": 1,
                }
                response = await client.post(
                    f"/api/v1/findings/{finding_id}/debate",
                    headers={"Idempotency-Key": "candidate-status"},
                    json=payload,
                )
                assert response.status_code == 422
                payload["evidence_refs"] = ["unlinked-snapshot"]
                rejected = await client.post(
                    f"/api/v1/findings/{finding_id}/debate",
                    headers={"Idempotency-Key": "unlinked-status"},
                    json=payload,
                )
                assert rejected.status_code == 422
                current = await client.get(f"/api/v1/findings/{finding_id}/debate")
                assert current.json()["finding"]["status"] == "open"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())
