"""Single-dispatch OpenAI-compatible chat-completions adapter."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from app.models.contracts import (
    Capability,
    ModelRequest,
    ModelResponse,
    ModelUsage,
    ProviderErrorKind,
    ProviderFailure,
    ToolCall,
)


@dataclass(frozen=True)
class OpenAICompatibleConfig:
    provider_id: str
    base_url: str
    model_id: str
    api_key: str = field(repr=False)
    timeout_seconds: float = 30.0


class OpenAICompatibleAdapter:
    def __init__(
        self,
        config: OpenAICompatibleConfig,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._client = client

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self._validate_capabilities(request)
        payload: dict[str, Any] = {
            "model": self._config.model_id,
            "messages": [
                message.model_dump(mode="json") for message in request.messages
            ],
        }
        if request.max_output_tokens is not None:
            payload["max_tokens"] = request.max_output_tokens
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.output_model is not None:
            schema = request.output_model.model_json_schema()
            if (
                urlsplit(self._config.base_url).hostname
                == "generativelanguage.googleapis.com"
            ):
                # Gemini's OpenAI-compatible endpoint rejects bounded nested
                # arrays and strings with a constraint-state limit. Pydantic
                # still enforces the complete schema on the returned JSON.
                schema = _gemini_compatible_schema(schema)
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": request.output_model.__name__,
                    "strict": True,
                    "schema": schema,
                },
            }
        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in request.tools
            ]

        owned_client = self._client is None
        client = self._client or httpx.AsyncClient(
            timeout=httpx.Timeout(self._config.timeout_seconds), follow_redirects=False
        )
        try:
            response = await client.post(
                f"{self._config.base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self._config.api_key}"},
                json=payload,
            )
        except httpx.TimeoutException:
            raise ProviderFailure(
                ProviderErrorKind.TIMEOUT, "Provider request timed out"
            ) from None
        except httpx.TransportError:
            raise ProviderFailure(
                ProviderErrorKind.CONNECTION, "Provider connection failed"
            ) from None
        finally:
            if owned_client:
                await client.aclose()

        if response.is_error:
            raise self._http_failure(response)
        try:
            body = response.json()
            return self._parse_response(body, request)
        except ProviderFailure:
            raise
        except (ValueError, TypeError, KeyError, IndexError):
            raise ProviderFailure(
                ProviderErrorKind.INVALID_OUTPUT,
                "Provider returned an invalid response",
            ) from None

    @staticmethod
    def _validate_capabilities(request: ModelRequest) -> None:
        supported = {Capability.CHAT}
        if request.output_model is not None:
            supported.add(Capability.JSON_SCHEMA)
        if request.tools:
            supported.add(Capability.TOOL_CALLING)
        if not request.required_capabilities.issubset(supported):
            raise ProviderFailure(
                ProviderErrorKind.UNSUPPORTED,
                "Request requires capabilities that are not represented in the request",
            )
        if (
            Capability.JSON_SCHEMA in request.required_capabilities
            and request.output_model is None
        ):
            raise ProviderFailure(
                ProviderErrorKind.UNSUPPORTED,
                "Structured output requires an output model",
            )
        if (
            Capability.TOOL_CALLING in request.required_capabilities
            and not request.tools
        ):
            raise ProviderFailure(
                ProviderErrorKind.UNSUPPORTED, "Tool calling requires tool definitions"
            )

    def _http_failure(self, response: httpx.Response) -> ProviderFailure:
        status = response.status_code
        if status == 429:
            retry_after: float | None = None
            raw_retry_after = response.headers.get("retry-after")
            if raw_retry_after:
                try:
                    retry_after = max(0.0, float(raw_retry_after))
                except ValueError:
                    try:
                        retry_time = parsedate_to_datetime(raw_retry_after)
                        retry_after = max(
                            0.0,
                            (retry_time - datetime.now(UTC)).total_seconds(),
                        )
                    except (TypeError, ValueError, OverflowError):
                        retry_after = None
            quota_codes = {
                "insufficient_quota",
                "billing_hard_limit_reached",
                "quota_exceeded",
            }
            try:
                error_info = response.json().get("error", {})
                provider_code = (
                    error_info.get("code") if isinstance(error_info, dict) else None
                )
            except (ValueError, TypeError, AttributeError):
                provider_code = None
            is_quota = (
                isinstance(provider_code, str) and provider_code.lower() in quota_codes
            )
            return ProviderFailure(
                ProviderErrorKind.QUOTA_EXHAUSTED
                if is_quota
                else ProviderErrorKind.RATE_LIMIT,
                "Provider quota exhausted"
                if is_quota
                else "Provider rate limit reached",
                status_code=status,
                retry_after_seconds=retry_after,
            )
        kinds = {
            401: ProviderErrorKind.AUTHENTICATION,
            403: ProviderErrorKind.AUTHENTICATION,
            404: ProviderErrorKind.MODEL_NOT_FOUND,
            400: ProviderErrorKind.INVALID_REQUEST,
            422: ProviderErrorKind.INVALID_REQUEST,
        }
        kind = kinds.get(
            status,
            ProviderErrorKind.SERVER
            if status >= 500
            else ProviderErrorKind.INVALID_REQUEST,
        )
        messages = {
            ProviderErrorKind.AUTHENTICATION: "Provider authentication failed",
            ProviderErrorKind.MODEL_NOT_FOUND: "Configured model was not found",
            ProviderErrorKind.INVALID_REQUEST: "Provider rejected the request",
            ProviderErrorKind.SERVER: "Provider service failed",
        }
        return ProviderFailure(kind, messages[kind], status_code=status)

    def _parse_response(self, body: Any, request: ModelRequest) -> ModelResponse:
        choice = body["choices"][0]
        message = choice["message"]
        content = message.get("content")
        structured_output = None
        if request.output_model is not None:
            if not isinstance(content, str) or not content.strip():
                raise ProviderFailure(
                    ProviderErrorKind.INVALID_OUTPUT,
                    "Provider returned empty structured output",
                )
            try:
                structured_output = request.output_model.model_validate_json(content)
            except (ValidationError, ValueError):
                raise ProviderFailure(
                    ProviderErrorKind.INVALID_OUTPUT,
                    "Provider output did not match the requested schema",
                ) from None

        calls: list[ToolCall] = []
        for raw_call in message.get("tool_calls") or []:
            function = raw_call["function"]
            try:
                arguments = json.loads(function["arguments"])
                if not isinstance(arguments, dict):
                    raise TypeError("tool arguments must be an object")
                calls.append(
                    ToolCall(
                        id=raw_call["id"], name=function["name"], arguments=arguments
                    )
                )
            except (ValueError, TypeError, KeyError):
                raise ProviderFailure(
                    ProviderErrorKind.INVALID_OUTPUT,
                    "Provider returned invalid tool arguments",
                ) from None

        raw_usage = body.get("usage") or {}
        return ModelResponse(
            provider_id=self._config.provider_id,
            model_id=self._config.model_id,
            content=content,
            structured_output=structured_output,
            tool_calls=tuple(calls),
            finish_reason=choice.get("finish_reason"),
            usage=ModelUsage(
                input_tokens=raw_usage.get("prompt_tokens"),
                output_tokens=raw_usage.get("completion_tokens"),
            ),
        )


def _gemini_compatible_schema(schema: Any) -> Any:
    """Remove output-size bounds Gemini cannot serve; local validation stays strict."""
    if isinstance(schema, list):
        return [_gemini_compatible_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    unsupported_bounds = {
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
    }
    return {
        key: _gemini_compatible_schema(value)
        for key, value in schema.items()
        if key not in unsupported_bounds
    }
