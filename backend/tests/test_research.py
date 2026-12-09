import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from alembic.config import Config
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.core.settings import settings
from app.db.database import create_domain_engine, get_session
from app.db.models.domain import (
    EvaluationSession,
    Finding,
    Idea,
    IdeaVersion,
    ResearchQuery,
    SourceSnapshot,
    ToolCall,
)
from app.main import app
from app.schemas.comparison import ComparisonUpdateRequest
from app.schemas.research import ResearchRequest
from app.services import comparison as comparison_service
from app.services import research as research_service
from app.services.tavily_adapter import TavilyAdapter, canonical_public_url
from app.services.tool_gateway import ExtractedPage, SearchResult, ToolUnavailable


class FakeProvider:
    def __init__(
        self, results: list[SearchResult], pages: list[ExtractedPage] | None = None
    ):
        self.results = results
        self.pages = pages or []

    async def search(self, query, region, language, limit):
        return self.results[:limit]

    async def extract(self, urls):
        return [page for page in self.pages if page.url in urls]


class DownProvider:
    async def search(self, query, region, language, limit):
        raise ToolUnavailable("offline")

    async def extract(self, urls):
        raise ToolUnavailable("offline")


def _setup(tmp_path: Path):
    db = tmp_path / "research.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    database_url = str(
        URL.create("sqlite+aiosqlite", database=str(db.resolve()).replace("\\", "/"))
    )
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")
    engine = create_domain_engine(database_url)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _seed(session: AsyncSession) -> tuple[str, str]:
    idea = Idea(
        title="Garden tool rental",
        idea_type="service",
        current_draft={"description": "A local tool rental."},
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
        graph_thread_id="research-seed-thread",
        draft_revision=idea.draft_revision,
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
        title="Local gardeners cannot rent electric garden tools",
        explanation="Local gardeners cannot rent electric garden tools for weekend jobs.",
        confidence=0.8,
        impact="medium",
        provenance={"basis": "ai_assessment"},
    )
    session.add(finding)
    await session.commit()
    return idea.id, finding.id


def test_research_joins_analysis_evaluation_and_replays_its_own_idempotency_key(
    tmp_path: Path,
):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            idea_id, _finding_id = await _seed(session)
            analysis = await session.scalar(
                select(EvaluationSession).where(
                    EvaluationSession.idea_id == idea_id,
                    EvaluationSession.idempotency_key == "analysis-seed",
                )
            )
            assert analysis is not None
            provider = FakeProvider([])
            payload = ResearchRequest(query="local garden tool libraries")

            first = await research_service.run_research(
                session, idea_id, "research-step-1", payload, provider=provider
            )
            assert first.evaluation_id == analysis.id
            query_count = await session.scalar(select(func.count(ResearchQuery.id)))
            call_count = await session.scalar(select(func.count(ToolCall.id)))

            replay = await research_service.run_research(
                session, idea_id, "research-step-1", payload, provider=provider
            )
            assert replay.query_id == first.query_id
            assert (
                await session.scalar(select(func.count(ResearchQuery.id)))
                == query_count
            )
            assert await session.scalar(select(func.count(ToolCall.id))) == call_count

            with pytest.raises(HTTPException) as conflict:
                await research_service.run_research(
                    session,
                    idea_id,
                    "research-step-1",
                    ResearchRequest(query="a different query"),
                    provider=provider,
                )
            assert conflict.value.status_code == 409

    try:
        asyncio.run(run())
    finally:
        asyncio.run(engine.dispose())


def test_research_saves_deduplicated_sources_and_contradictory_evidence(tmp_path: Path):
    engine, sessions = _setup(tmp_path)
    url = "https://example.org/garden-tools?ref=first"
    provider = FakeProvider(
        [
            SearchResult("Local Tool Hire", url, "snippet"),
            SearchResult(
                "Duplicate", "https://EXAMPLE.org/garden-tools/#section", "duplicate"
            ),
        ],
        [
            ExtractedPage(
                url, "Local gardeners can rent electric garden tools for weekend jobs."
            )
        ],
    )

    async def run() -> None:
        async with sessions() as session:
            idea_id, finding_id = await _seed(session)
            payload = ResearchRequest(
                query="rent electric garden tools", finding_ids=[finding_id]
            )
            result = await research_service.run_research(
                session, idea_id, "research-1", payload, provider=provider
            )
            assert result.status == "completed"
            assert len(result.sources) == 1
            assert result.duplicate_count == 1
            assert result.sources[0].canonical_url == "https://example.org/garden-tools"
            assert result.sources[0].evidence_statuses[finding_id] == "contradicting"
            assert result.contradictory_evidence_visible is True
            calls = list(
                (
                    await session.scalars(
                        select(ToolCall).where(
                            ToolCall.evaluation_id == result.evaluation_id
                        )
                    )
                ).all()
            )
            assert {call.tool_name for call in calls} == {
                "tavily.search",
                "tavily.extract",
            }

            replay = await research_service.run_research(
                session, idea_id, "research-1", payload, provider=DownProvider()
            )
            assert replay.sources == result.sources
            snapshot = await session.scalar(
                select(SourceSnapshot).where(
                    SourceSnapshot.research_query_id == replay.query_id
                )
            )
            snapshot.stale_after = datetime.now(UTC) - timedelta(days=1)
            await session.commit()
            stale = await research_service._load_research_response(
                session,
                replay.evaluation_id,
                await session.get(ResearchQuery, replay.query_id),
            )
            assert stale.sources[0].freshness_status == "stale"

            comparison = await comparison_service.save_differentiation(
                session,
                idea_id,
                ComparisonUpdateRequest.model_validate(
                    {
                        "features": [
                            {
                                "key": "Weekend rentals",
                                "entries": [
                                    {
                                        "source_id": None,
                                        "status": "present",
                                        "value": "Available for local gardeners",
                                    },
                                    {
                                        "source_id": result.sources[0].id,
                                        "status": "present",
                                        "evidence_snapshot_id": snapshot.id,
                                    },
                                ],
                            }
                        ]
                    }
                ),
            )
            feature = comparison.features[0]
            idea_cell = next(cell for cell in feature.cells if cell.source_id is None)
            candidate_cell = next(
                cell for cell in feature.cells if cell.source_id is not None
            )
            assert idea_cell.basis == "user_provided"
            assert candidate_cell.basis == "research"
            assert candidate_cell.evidence is not None
            assert candidate_cell.evidence.excerpt == snapshot.excerpt_text

    asyncio.run(run())
    asyncio.run(engine.dispose())


def test_empty_and_unavailable_searches_are_saved_without_sources(tmp_path: Path):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            idea_id, _ = await _seed(session)
            empty = await research_service.run_research(
                session,
                idea_id,
                "empty-search",
                ResearchRequest(query="no matching source"),
                provider=FakeProvider([]),
            )
            unavailable = await research_service.run_research(
                session,
                idea_id,
                "offline-search",
                ResearchRequest(query="provider unavailable"),
                provider=DownProvider(),
            )
            assert empty.status == "empty" and empty.sources == []
            assert "not found" in empty.message.lower()
            assert unavailable.status == "unavailable" and unavailable.sources == []
            assert await session.scalar(
                select(ResearchQuery).where(ResearchQuery.id == empty.query_id)
            )
            assert await session.scalar(
                select(ResearchQuery).where(ResearchQuery.id == unavailable.query_id)
            )

    asyncio.run(run())
    asyncio.run(engine.dispose())


def test_unsafe_results_are_rejected_and_failed_extraction_is_partial(tmp_path: Path):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            idea_id, _ = await _seed(session)
            unsafe = await research_service.run_research(
                session,
                idea_id,
                "unsafe-search",
                ResearchRequest(query="find a public source"),
                provider=FakeProvider(
                    [SearchResult("Private", "http://127.0.0.1/admin", "internal")]
                ),
            )
            assert unsafe.status == "partial"
            assert unsafe.sources == []
            assert unsafe.rejected_count == 1
            assert "rejected as unsafe" in unsafe.message

            partial = await research_service.run_research(
                session,
                idea_id,
                "extract-failed-search",
                ResearchRequest(query="find an extractable source"),
                provider=FakeProvider(
                    [
                        SearchResult(
                            "Public", "https://example.org/page", "search snippet"
                        )
                    ]
                ),
            )
            assert partial.status == "partial"
            assert partial.sources[0].extraction_status == "failed"
            assert partial.sources[0].excerpt == "search snippet"

    asyncio.run(run())
    asyncio.run(engine.dispose())


def test_page_budget_is_enforced_across_the_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, sessions = _setup(tmp_path)
    monkeypatch.setattr(settings, "research_max_pages_per_run", 1)
    provider = FakeProvider(
        [
            SearchResult("Page one", "https://example.org/one", "one text"),
            SearchResult("Page two", "https://example.org/two", "two text"),
        ],
        [
            ExtractedPage("https://example.org/one", "one text"),
            ExtractedPage("https://example.org/two", "two text"),
        ],
    )

    async def run() -> None:
        async with sessions() as session:
            idea_id, _ = await _seed(session)
            first = await research_service.run_research(
                session,
                idea_id,
                "budget-first",
                ResearchRequest(query="first bounded search"),
                provider=provider,
            )
            assert len(first.sources) == 1
            assert first.budgets["pages_used"] == 1
            with pytest.raises(HTTPException) as error:
                await research_service.run_research(
                    session,
                    idea_id,
                    "budget-second",
                    ResearchRequest(query="second bounded search"),
                    provider=provider,
                )
            assert error.value.status_code == 409
            await session.rollback()

    asyncio.run(run())
    asyncio.run(engine.dispose())


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/admin",
        "http://127.0.0.1/",
        "http://169.254.169.254/latest/meta-data",
        "https://service.internal/",
        "file:///etc/passwd",
        "https://user:password@example.org/",
    ],
)
def test_malicious_or_nonpublic_source_urls_are_rejected(url: str):
    with pytest.raises(ValueError):
        canonical_public_url(url)


def test_public_url_normalization_and_tavily_credentials_are_server_side():
    assert (
        canonical_public_url("HTTPS://Example.ORG:443/path/?tracking=1#section")
        == "https://example.org/path"
    )
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "results": [
                    {"title": "A", "url": "https://example.org/", "content": "text"}
                ]
            },
        )
    )

    async def run() -> None:
        async def public_resolver(host: str, port: int) -> list[str]:
            assert host == "example.org" and port == 443
            return ["93.184.216.34"]

        adapter = TavilyAdapter(
            "test-only-placeholder", transport=transport, resolver=public_resolver
        )
        results = await adapter.search("test", None, None, 2)
        assert results[0].url == "https://example.org/"

    asyncio.run(run())


def test_research_api_persists_provider_unavailable_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    engine, sessions = _setup(tmp_path)
    monkeypatch.setattr(research_service, "TavilyAdapter", lambda: DownProvider())

    async def run() -> None:
        async with sessions() as session:
            idea_id, _ = await _seed(session)

        async def override_session() -> AsyncIterator[AsyncSession]:
            async with sessions() as session:
                yield session

        app.dependency_overrides[get_session] = override_session
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.post(
                    f"/api/v1/ideas/{idea_id}/research",
                    headers={"Idempotency-Key": "api-research"},
                    json={"query": "public market alternatives"},
                )
                assert response.status_code == 200
                assert response.json()["status"] == "unavailable"
                assert response.json()["sources"] == []
                assert response.headers.get("x-request-id")
                latest = await client.get(f"/api/v1/ideas/{idea_id}/research")
                assert latest.status_code == 200
                assert latest.json()["status"] == "unavailable"
        finally:
            app.dependency_overrides.pop(get_session, None)

    asyncio.run(run())
    asyncio.run(engine.dispose())


def test_differentiation_api_reads_and_validates_saved_evidence(tmp_path: Path):
    engine, sessions = _setup(tmp_path)

    async def run() -> None:
        async with sessions() as session:
            idea_id, _ = await _seed(session)
            result = await research_service.run_research(
                session,
                idea_id,
                "api-diff-research",
                ResearchRequest(query="bike rental alternatives"),
                provider=FakeProvider(
                    [
                        SearchResult(
                            "Bike Co-op",
                            "https://example.org/bikes",
                            "Weekend rentals available.",
                        )
                    ],
                    [
                        ExtractedPage(
                            "https://example.org/bikes", "Weekend rentals available."
                        )
                    ],
                ),
            )
            source = result.sources[0]
            snapshot = await session.scalar(
                select(SourceSnapshot).where(
                    SourceSnapshot.research_query_id == result.query_id
                )
            )
            idea = await session.get(Idea, idea_id)
            assert idea is not None

        async def override_session() -> AsyncIterator[AsyncSession]:
            async with sessions() as session:
                yield session

        app.dependency_overrides[get_session] = override_session
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                before = await client.get(f"/api/v1/ideas/{idea_id}/differentiation")
                assert before.status_code == 200
                assert before.json()["candidates"][0]["source_id"] == source.id

                body = {
                    "features": [
                        {
                            "key": "Weekend rentals",
                            "entries": [
                                {"source_id": None, "status": "unknown"},
                                {
                                    "source_id": source.id,
                                    "status": "present",
                                    "evidence_snapshot_id": snapshot.id,
                                },
                            ],
                        }
                    ]
                }
                saved = await client.put(
                    f"/api/v1/ideas/{idea_id}/differentiation", json=body
                )
                assert saved.status_code == 200
                source_cell = next(
                    cell
                    for cell in saved.json()["features"][0]["cells"]
                    if cell["source_id"] == source.id
                )
                assert source_cell["evidence"]["snapshot_id"] == snapshot.id

                body["features"][0]["entries"][1]["evidence_snapshot_id"] = (
                    "wrong-snapshot"
                )
                rejected = await client.put(
                    f"/api/v1/ideas/{idea_id}/differentiation", json=body
                )
                assert rejected.status_code == 422
        finally:
            app.dependency_overrides.pop(get_session, None)

    asyncio.run(run())
    asyncio.run(engine.dispose())
