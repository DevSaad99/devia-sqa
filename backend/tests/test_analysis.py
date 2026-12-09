import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.db.database import create_domain_engine, get_session
from app.db.models.domain import EvaluationEvent, Finding, LlmCall, LlmOperation
from app.main import app
from app.models.contracts import (
    Capability,
    ModelResponse,
    ModelUsage,
)
from app.models.openai_compatible import OpenAICompatibleAdapter
from app.models.registry import EligibleTask
from app.models.router import RouteCandidate
from app.schemas.analysis import AnalysisGeneration, GeneratedFinding
from app.services import analysis as analysis_service
from app.services.llm_usage import LLMUsageManager


def _setup_api(tmp_path: Path):
    database_path = tmp_path / "analysis.db"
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
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    return engine, sessions


async def _create_idea(
    client: AsyncClient,
    *,
    key: str,
    description: str,
    known_context: bool = False,
) -> str:
    context = {}
    if known_context:
        context = {
            "customer": {"value": "Local gardeners", "certainty": "known"},
            "region": {"value": "Lahore", "certainty": "known"},
            "budget": {"amount": 10000, "currency": "PKR", "certainty": "known"},
            "goal": {"value": "Reduce tool costs", "certainty": "known"},
            "stage": {"value": "Early draft", "certainty": "known"},
            "skills_resources": {"value": "Volunteer time", "certainty": "known"},
            "constraints": {"value": "Weekend access", "certainty": "known"},
        }
    response = await client.post(
        "/api/v1/ideas",
        headers={"Idempotency-Key": key},
        json={
            "title": "Community tool library",
            "description": description,
            "idea_type": "service",
            "context": context,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_low_information_analysis_is_saved_as_incomplete_without_model_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, sessions = _setup_api(tmp_path)

    def no_model_call(*_args, **_kwargs):
        raise AssertionError("low-information analysis must not call a model")

    monkeypatch.setattr(analysis_service, "build_llm_usage_manager", no_model_call)

    async def exercise_api() -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            idea_id = await _create_idea(
                client, key="low-info-create", description="A short idea."
            )
            response = await client.post(
                f"/api/v1/ideas/{idea_id}/analysis",
                headers={"Idempotency-Key": "low-info-analysis"},
            )
            assert response.status_code == 200, response.text
            payload = response.json()
            assert payload["status"] == "incomplete"
            assert payload["assessment_incomplete"] is True
            assert len(payload["findings"]) == 7
            assert all(
                finding["finding_type"] == "missing_information"
                and finding["basis"] == "user_provided"
                and finding["confidence"] == 1.0
                for finding in payload["findings"]
            )
            assert "No external research has run" in " ".join(payload["limitations"])

            replay = await client.post(
                f"/api/v1/ideas/{idea_id}/analysis",
                headers={"Idempotency-Key": "low-info-analysis"},
            )
            assert replay.json() == payload
            latest = await client.get(f"/api/v1/ideas/{idea_id}/analysis")
            assert latest.json() == payload

            async with sessions() as session:
                assert await session.scalar(select(func.count(LlmCall.id))) == 0
                assert await session.scalar(select(func.count(Finding.id))) == 7

    try:
        asyncio.run(exercise_api())
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def test_missing_provider_pauses_without_generating_ai_findings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, sessions = _setup_api(tmp_path)
    from app.core.settings import settings

    monkeypatch.setattr(settings, "llm_providers_json", "[]")

    async def exercise_api() -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            idea_id = await _create_idea(
                client,
                key="no-provider-create",
                description="A detailed idea about sharing tools with residents in one neighborhood.",
            )
            response = await client.post(
                f"/api/v1/ideas/{idea_id}/analysis",
                headers={"Idempotency-Key": "no-provider-analysis"},
            )
            assert response.status_code == 200, response.text
            payload = response.json()
            assert payload["status"] == "waiting_for_provider"
            assert payload["assessment_incomplete"] is True
            assert payload["provider_id"] is None
            assert payload["model_id"] is None
            assert all(
                finding["finding_type"] == "missing_information"
                for finding in payload["findings"]
            )

            async with sessions() as session:
                assert await session.scalar(select(func.count(LlmCall.id))) == 0
                operations = list((await session.scalars(select(LlmOperation))).all())
                assert len(operations) == 1
                assert operations[0].status == "paused"
                events = list((await session.scalars(select(EvaluationEvent))).all())
                assert [event.event_type for event in events] == [
                    "analysis_waiting_for_provider"
                ]

    try:
        asyncio.run(exercise_api())
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def test_structured_analysis_uses_llm_usage_manager_and_preserves_provenance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, _sessions = _setup_api(tmp_path)
    generated = AnalysisGeneration(
        findings=[
            GeneratedFinding(
                title="A defined first group",
                explanation="The idea identifies local gardeners as early users.",
                why_it_matters="A clear first group helps scope a small pilot.",
                finding_type="strength",
                impact="medium",
                confidence=0.82,
            ),
            GeneratedFinding(
                title="Repeat use is an assumption",
                explanation="The description does not establish how often tools are needed.",
                why_it_matters="Usage frequency could affect availability and maintenance.",
                finding_type="assumption",
                impact="high",
                confidence=0.63,
            ),
        ],
        incomplete=False,
        limitations=[],
    )
    provider_id = "test-provider"
    model_id = "analysis-mock"

    class Adapter:
        calls = 0

        async def complete(self, _request):
            self.calls += 1
            return ModelResponse(
                provider_id=provider_id,
                model_id=model_id,
                content=None,
                structured_output=generated,
                usage=ModelUsage(input_tokens=35, output_tokens=28),
            )

    adapter = Adapter()
    candidate = RouteCandidate(
        provider_id=provider_id,
        model_id=model_id,
        protocol="openai_compatible",
        account_group="test-account",
        priority=1,
        enabled=True,
        key_present=True,
        capabilities=frozenset({Capability.CHAT, Capability.JSON_SCHEMA}),
        eligible_tasks=frozenset({EligibleTask.ANALYSIS}),
    )

    def manager_factory(session_factory):
        return LLMUsageManager(
            session_factory,
            [candidate],
            {(provider_id, model_id): adapter},
            cache_enabled=False,
        )

    monkeypatch.setattr(analysis_service, "build_llm_usage_manager", manager_factory)

    async def exercise_api() -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            idea_id = await _create_idea(
                client,
                key="analysis-create",
                description="A neighborhood service that lends shared tools to local gardeners.",
                known_context=True,
            )
            headers = {"Idempotency-Key": "analysis-run-1"}
            response = await client.post(
                f"/api/v1/ideas/{idea_id}/analysis", headers=headers
            )
            assert response.status_code == 200, response.text
            payload = response.json()
            async with _sessions() as session:
                diagnostic_calls = list((await session.scalars(select(LlmCall))).all())
            assert payload["status"] == "completed", {
                "response": payload,
                "calls": [(call.outcome, call.error_kind) for call in diagnostic_calls],
                "adapter_calls": adapter.calls,
            }
            assert payload["assessment_incomplete"] is False
            assert (payload["provider_id"], payload["model_id"]) == (
                provider_id,
                model_id,
            )
            assert len(payload["findings"]) == 2
            assert {item["basis"] for item in payload["findings"]} == {
                "ai_assessment",
                "assumption",
            }
            assert all(item["source_ids"] == [] for item in payload["findings"])
            assert payload["findings"][0]["confidence"] == 0.82
            assert payload["findings"][0]["impact"] == "medium"

            replay = await client.post(
                f"/api/v1/ideas/{idea_id}/analysis", headers=headers
            )
            assert replay.json() == payload
            assert adapter.calls == 1

            edited = await client.patch(
                f"/api/v1/ideas/{idea_id}",
                headers={
                    "If-Match": '"draft-1"',
                    "Idempotency-Key": "analysis-draft-edit",
                },
                json={
                    "description": "A neighborhood tool service for gardeners and small community groups."
                },
            )
            assert edited.status_code == 200
            assert edited.json()["draft_revision"] == 2
            updated_analysis = await client.post(
                f"/api/v1/ideas/{idea_id}/analysis", headers=headers
            )
            assert updated_analysis.status_code == 200
            assert updated_analysis.json()["evaluation_id"] != payload["evaluation_id"]
            assert updated_analysis.json()["draft_revision"] == 2
            assert adapter.calls == 2

            async with _sessions() as session:
                calls = list((await session.scalars(select(LlmCall))).all())
                findings = list((await session.scalars(select(Finding))).all())
                assert len(calls) == 2
                assert calls[0].provider == provider_id
                assert calls[0].model == model_id
                assert calls[0].input_hash is not None
                assert len(findings) == 4
                assert all("local gardeners" not in str(call.usage) for call in calls)

    try:
        asyncio.run(exercise_api())
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def test_analysis_runs_through_real_router_and_openai_compatible_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, sessions = _setup_api(tmp_path)
    from app.core.settings import settings
    from app.services import model_runtime

    provider_id = "local-fake-provider"
    model_id = "analysis-json-model"
    monkeypatch.setattr(
        settings,
        "llm_providers_json",
        json.dumps(
            [
                {
                    "provider_id": provider_id,
                    "protocol": "openai_compatible",
                    "base_url": "https://provider.test.invalid/v1",
                    "api_key_env": "OPENAI_API_KEY",
                    "account_group": "local-fake-account",
                    "priority": 1,
                    "models": [
                        {
                            "model_id": model_id,
                            "enabled": True,
                            "capabilities": ["chat", "json_schema"],
                            "eligible_tasks": ["analysis"],
                        }
                    ],
                }
            ]
        ),
    )
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("local-test-placeholder"))

    def provider_response(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer local-test-placeholder"
        body = json.loads(request.content)
        assert body["model"] == model_id
        assert body["response_format"]["type"] == "json_schema"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "findings": [
                                        {
                                            "title": "Volunteer capacity is unknown",
                                            "explanation": "The submitted idea does not say how many volunteers are available.",
                                            "why_it_matters": "Volunteer capacity affects how often the service can operate.",
                                            "finding_type": "assumption",
                                            "impact": "medium",
                                            "confidence": 0.7,
                                        }
                                    ],
                                    "incomplete": False,
                                    "limitations": [],
                                }
                            )
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 41, "completion_tokens": 32},
            },
        )

    provider_client = httpx.AsyncClient(
        transport=httpx.MockTransport(provider_response)
    )
    monkeypatch.setattr(
        model_runtime,
        "OpenAICompatibleAdapter",
        lambda config: OpenAICompatibleAdapter(config, client=provider_client),
    )

    async def exercise_api() -> None:
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                idea_id = await _create_idea(
                    client,
                    key="real-adapter-analysis-create",
                    description="A neighborhood service that lends shared tools to local gardeners.",
                    known_context=True,
                )
                response = await client.post(
                    f"/api/v1/ideas/{idea_id}/analysis",
                    headers={"Idempotency-Key": "real-adapter-analysis-run"},
                )
                assert response.status_code == 200, response.text
                payload = response.json()
                assert payload["status"] == "completed"
                assert (payload["provider_id"], payload["model_id"]) == (
                    provider_id,
                    model_id,
                )
                assert (
                    payload["findings"][0]["title"] == "Volunteer capacity is unknown"
                )
                async with sessions() as session:
                    call = await session.scalar(select(LlmCall))
                    assert call is not None
                    assert (call.provider, call.model, call.outcome) == (
                        provider_id,
                        model_id,
                        "succeeded",
                    )
                    assert call.usage == {"input_tokens": 41, "output_tokens": 32}
        finally:
            await provider_client.aclose()

    try:
        asyncio.run(exercise_api())
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())
