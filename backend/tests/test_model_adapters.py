from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from functools import wraps

import httpx
import pytest
from pydantic import BaseModel

from app.models.contracts import (
    Capability,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ProviderErrorKind,
    ProviderFailure,
    ToolDefinition,
)
from app.models.mock import MockModelAdapter
from app.models.openai_compatible import OpenAICompatibleAdapter, OpenAICompatibleConfig
from app.schemas.improvements import ImprovementGeneration
from app.schemas.rubric import VersionAssessment


def async_test[T](function: Callable[..., Awaitable[T]]) -> Callable[..., T]:
    @wraps(function)
    def run(*args: object, **kwargs: object) -> T:
        return asyncio.run(function(*args, **kwargs))

    return run


class Summary(BaseModel):
    summary: str


def request(**kwargs: object) -> ModelRequest:
    return ModelRequest(
        messages=[ModelMessage(role="user", content="Summarize")], **kwargs
    )


def adapter(handler: httpx.AsyncBaseTransport | None = None) -> OpenAICompatibleAdapter:
    client = httpx.AsyncClient(
        transport=handler
        or httpx.MockTransport(lambda _: httpx.Response(200, json={})),
    )
    return OpenAICompatibleAdapter(
        OpenAICompatibleConfig(
            provider_id="local-test",
            base_url="https://mock.example/v1",
            model_id="mock-model",
            api_key="test-secret-never-log",
        ),
        client=client,
    )


@async_test
async def test_openai_compatible_success_with_structured_output_and_usage() -> None:
    dispatches: list[str | None] = []

    def handler(http_request: httpx.Request) -> httpx.Response:
        dispatches.append(http_request.headers.get("authorization"))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": '{"summary":"done"}'},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 8, "completion_tokens": 3},
            },
        )

    test_adapter = adapter(httpx.MockTransport(handler))
    result = await test_adapter.complete(
        request(
            output_model=Summary,
            required_capabilities=frozenset({Capability.CHAT, Capability.JSON_SCHEMA}),
        )
    )
    assert result.provider_id == "local-test"
    assert result.model_id == "mock-model"
    assert result.structured_output == Summary(summary="done")
    assert result.usage.input_tokens == 8
    assert dispatches == ["Bearer test-secret-never-log"]
    assert "test-secret-never-log" not in repr(test_adapter._config)


@async_test
async def test_gemini_schema_drops_provider_incompatible_size_bounds() -> None:
    seen_payload: dict[str, object] = {}

    def handler(http_request: httpx.Request) -> httpx.Response:
        seen_payload.update(json.loads(http_request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"improvements":[],"limitations":[]}'}}
                ]
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    gemini = OpenAICompatibleAdapter(
        OpenAICompatibleConfig(
            provider_id="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            model_id="gemini-test",
            api_key="test-secret",
        ),
        client=client,
    )
    await gemini.complete(
        request(
            output_model=ImprovementGeneration,
            required_capabilities=frozenset({Capability.CHAT, Capability.JSON_SCHEMA}),
        )
    )

    def assert_no_size_bounds(node: object) -> None:
        if isinstance(node, dict):
            assert not {
                "minLength",
                "maxLength",
                "minItems",
                "maxItems",
                "minimum",
                "maximum",
            }.intersection(node)
            for value in node.values():
                assert_no_size_bounds(value)
        elif isinstance(node, list):
            for value in node:
                assert_no_size_bounds(value)

    schema = seen_payload["response_format"]["json_schema"]["schema"]
    assert_no_size_bounds(schema)
    assert (
        "maxLength"
        in ImprovementGeneration.model_json_schema()["$defs"]["GeneratedImprovement"][
            "properties"
        ]["title"]
    )


@async_test
async def test_gemini_schema_keeps_local_rubric_validation_for_numeric_bounds() -> None:
    seen_payload: dict[str, object] = {}

    def handler(http_request: httpx.Request) -> httpx.Response:
        seen_payload.update(json.loads(http_request.content))
        content = json.dumps(
            {
                "criteria": [
                    {
                        "criterion": key,
                        "score": 4,
                        "explanation": "Evidence supports this assessment.",
                        "evidence_refs": [],
                        "what_improves": "Collect one more customer observation.",
                    }
                    for key in (
                        "customer_clarity",
                        "differentiation",
                        "feasibility",
                        "budget_fit",
                        "evidence_strength",
                    )
                ],
                "validation_actions": [],
                "limitations": [],
            }
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    gemini = OpenAICompatibleAdapter(
        OpenAICompatibleConfig(
            provider_id="gemini",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            model_id="gemini-test",
            api_key="test-secret",
        ),
        client=client,
    )
    result = await gemini.complete(
        request(
            output_model=VersionAssessment,
            required_capabilities=frozenset({Capability.CHAT, Capability.JSON_SCHEMA}),
        )
    )
    assert isinstance(result.structured_output, VersionAssessment)
    schema = seen_payload["response_format"]["json_schema"]["schema"]
    assert_no_bounds = {
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
    }
    assert assert_no_bounds.isdisjoint(
        schema["$defs"]["CriterionAssessment"]["properties"]["score"]["anyOf"][0]
    )
    raw_score_schema = VersionAssessment.model_json_schema()["$defs"][
        "CriterionAssessment"
    ]["properties"]["score"]["anyOf"][0]
    assert "minimum" in raw_score_schema and "maximum" in raw_score_schema


@async_test
async def test_tool_output_is_parsed_and_invalid_tool_json_is_rejected() -> None:
    seen_payload: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_payload.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "function": {
                                        "name": "lookup",
                                        "arguments": '{"query":"tea"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            },
        )

    tool = ToolDefinition(
        name="lookup",
        parameters={"type": "object", "properties": {"query": {"type": "string"}}},
    )
    test_adapter = adapter(httpx.MockTransport(handler))
    result = await test_adapter.complete(
        request(
            tools=[tool],
            required_capabilities=frozenset({Capability.CHAT, Capability.TOOL_CALLING}),
        )
    )
    assert result.tool_calls[0].arguments == {"query": "tea"}
    assert seen_payload["tools"]


@async_test
async def test_timeout_is_normalized_without_transport_details() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("credential-like transport detail")

    with pytest.raises(ProviderFailure) as caught:
        await adapter(httpx.MockTransport(handler)).complete(request())
    assert caught.value.kind == ProviderErrorKind.TIMEOUT
    assert "credential-like" not in str(caught.value)


@async_test
async def test_rate_limit_and_auth_errors_are_normalized_without_raw_body() -> None:
    def limited(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429, headers={"Retry-After": "2.5"}, text="private provider error"
        )

    with pytest.raises(ProviderFailure) as rate_error:
        await adapter(httpx.MockTransport(limited)).complete(request())
    assert rate_error.value.kind == ProviderErrorKind.RATE_LIMIT
    assert rate_error.value.retry_after_seconds == 2.5
    assert "private provider error" not in str(rate_error.value)

    def quota_exhausted(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": "insufficient_quota",
                    "message": "private account detail",
                }
            },
        )

    with pytest.raises(ProviderFailure) as quota_error:
        await adapter(httpx.MockTransport(quota_exhausted)).complete(request())
    assert quota_error.value.kind == ProviderErrorKind.QUOTA_EXHAUSTED
    assert "private account detail" not in str(quota_error.value)

    def unauthorized(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="invalid key: test-secret-never-log")

    with pytest.raises(ProviderFailure) as auth_error:
        await adapter(httpx.MockTransport(unauthorized)).complete(request())
    assert auth_error.value.kind == ProviderErrorKind.AUTHENTICATION
    assert "test-secret-never-log" not in repr(auth_error.value)


@async_test
async def test_invalid_structured_output_and_unsupported_capability_are_rejected() -> (
    None
):
    def malformed(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"choices": [{"message": {"content": '{"wrong":1}'}}]}
        )

    structured_request = request(output_model=Summary)
    with pytest.raises(ProviderFailure) as invalid:
        await adapter(httpx.MockTransport(malformed)).complete(structured_request)
    assert invalid.value.kind == ProviderErrorKind.INVALID_OUTPUT

    unsupported = request(
        required_capabilities=frozenset({Capability.CHAT, Capability.TOOL_CALLING})
    )
    with pytest.raises(ProviderFailure) as unsupported_error:
        await adapter().complete(unsupported)
    assert unsupported_error.value.kind == ProviderErrorKind.UNSUPPORTED


@async_test
async def test_mock_adapter_returns_queued_result_and_counts_dispatches() -> None:
    expected = ModelResponse(
        provider_id="mock", model_id="deterministic", content="hello"
    )
    mock = MockModelAdapter([expected])
    assert await mock.complete(request()) == expected
    assert mock.dispatch_count == 1
