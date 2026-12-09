from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from functools import wraps

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr, ValidationError

from app.core.settings import settings
from app.models.contracts import ModelMessage, ModelRequest
from app.models.openai_compatible import OpenAICompatibleAdapter, OpenAICompatibleConfig
from app.models.registry import ProviderRegistry


def async_test[T](function: Callable[..., Awaitable[T]]) -> Callable[..., T]:
    @wraps(function)
    def run(*args: object, **kwargs: object) -> T:
        return asyncio.run(function(*args, **kwargs))

    return run


def config(
    *,
    provider_id: str = "local",
    model_id: str = "mock-model",
    base_url: str = "https://api.example.com/v1",
    api_key_env: str = "OPENAI_API_KEY",
    priority: int = 10,
    enabled: bool = True,
    capabilities: list[str] | None = None,
    eligible_tasks: list[str] | None = None,
) -> dict[str, object]:
    return {
        "provider_id": provider_id,
        "protocol": "openai_compatible",
        "base_url": base_url,
        "api_key_env": api_key_env,
        "account_group": f"{provider_id}-account",
        "priority": priority,
        "models": [
            {
                "model_id": model_id,
                "enabled": enabled,
                "capabilities": capabilities or ["chat", "json_schema"],
                "eligible_tasks": eligible_tasks or ["analysis", "debate"],
            }
        ],
    }


def test_registry_rejects_invalid_json_protocol_urls_and_task_capabilities() -> None:
    with pytest.raises(ValueError, match="valid JSON"):
        ProviderRegistry.from_json("not-json", allow_local=True)

    with pytest.raises(ValidationError, match="unknown provider protocol"):
        item = config()
        item["protocol"] = "unsupported-native"
        ProviderRegistry(providers=(item,))

    with pytest.raises(ValueError, match="HTTPS"):
        item = config(base_url="http://api.example.com/v1")
        ProviderRegistry.from_json(json.dumps([item]), allow_local=True)

    with pytest.raises(ValueError, match="only in development"):
        item = config(base_url="http://127.0.0.1:8081/v1")
        ProviderRegistry.from_json(json.dumps([item]), allow_local=False)

    with pytest.raises(ValidationError, match="must support chat"):
        item = config(capabilities=["json_schema"])
        ProviderRegistry(providers=(item,))


def test_registry_rejects_duplicate_ids_and_invalid_limits() -> None:
    item = config()
    with pytest.raises(ValidationError, match="duplicate provider IDs"):
        ProviderRegistry(providers=(item, item))

    duplicate_models = config()
    duplicate_models["models"] = [
        {**duplicate_models["models"][0]},
        {**duplicate_models["models"][0]},
    ]
    with pytest.raises(ValidationError, match="duplicate model IDs"):
        ProviderRegistry(providers=(duplicate_models,))

    invalid_limit = config()
    invalid_limit["models"][0]["max_output_tokens"] = 0
    with pytest.raises(ValidationError):
        ProviderRegistry(providers=(invalid_limit,))


def test_redacted_status_sorts_configuration_and_disables_missing_credentials() -> None:
    first = config(provider_id="zeta", priority=20)
    second = config(provider_id="alpha", priority=1, enabled=False)
    registry = ProviderRegistry(providers=(first, second))

    statuses = registry.redacted_status({}, environment={})

    assert [status["provider_id"] for status in statuses] == ["alpha", "zeta"]
    assert statuses[0]["configured_enabled"] is False
    assert statuses[0]["disabled_reason"] == "disabled_by_config"
    assert statuses[1]["enabled"] is False
    assert statuses[1]["key_present"] is False
    assert statuses[1]["disabled_reason"] == "missing_key"
    assert all(
        "api_key" not in key.lower() and "secret" not in key.lower()
        for status in statuses
        for key in status
    )


@async_test
async def test_api_returns_only_redacted_provider_status() -> None:
    configured = config()
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(settings, "llm_providers_json", json.dumps([configured]))
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("phase6-test-secret"))
    try:
        response = await _get_provider_settings()
    finally:
        monkeypatch.undo()

    assert response.status_code == 200
    assert response.json()[0]["key_present"] is True
    assert response.json()[0]["enabled"] is True
    assert "phase6-test-secret" not in response.text
    assert "OPENAI_API_KEY" not in response.text


@async_test
async def test_malformed_settings_fail_closed_with_safe_status() -> None:
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(settings, "llm_providers_json", "{malformed secret value}")
    try:
        response = await _get_provider_settings()
    finally:
        monkeypatch.undo()
    assert response.status_code == 503
    assert "malformed secret value" not in response.text


async def _get_provider_settings() -> httpx.Response:
    from app.main import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        return await client.get("/api/v1/settings/providers")


@async_test
async def test_registered_local_mock_endpoint_uses_same_adapter_without_business_changes() -> (
    None
):
    local_provider = config(base_url="http://127.0.0.1:8081/v1")
    registry = ProviderRegistry.from_json(
        json.dumps([local_provider]), allow_local=True
    )
    provider = registry.providers[0]
    model = provider.models[0]

    mock_server = FastAPI()

    @mock_server.post("/v1/chat/completions")
    async def complete(_: dict[str, object]) -> dict[str, object]:
        return {"choices": [{"message": {"content": "local mock response"}}]}

    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=mock_server), base_url=provider.base_url
    )
    adapter = OpenAICompatibleAdapter(
        OpenAICompatibleConfig(
            provider_id=provider.provider_id,
            base_url=provider.base_url,
            model_id=model.model_id,
            api_key="local-test-only",
        ),
        client=client,
    )
    try:
        result = await adapter.complete(
            ModelRequest(messages=[ModelMessage(role="user", content="hello")])
        )
    finally:
        await client.aclose()

    assert result.content == "local mock response"
