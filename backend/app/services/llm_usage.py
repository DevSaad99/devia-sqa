"""Central model dispatch, idempotency, exact caching, and usage audit."""

from __future__ import annotations

import hashlib
import json
import time
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.settings import Settings, settings
from app.db.base import utc_now
from app.db.models.domain import Artifact, LlmCall, LlmOperation, SessionDispatchCounter
from app.models.contracts import (
    ModelRequest,
    ModelResponse,
    ModelUsage,
    ProviderErrorKind,
    ProviderFailure,
    ToolCall,
)
from app.models.registry import EligibleTask
from app.models.router import (
    DispatchAttempt,
    DispatchLedger,
    ModelDispatcher,
    ModelRouter,
    PauseReason,
    RouteCandidate,
    RouteOutcome,
    RouterPolicy,
    RouteStatus,
)


class LLMUsageConflict(Exception):
    """Raised when an idempotency key is reused with different inputs."""


class LLMOperationInProgress(Exception):
    """Raised when a matching idempotent operation is already running."""


@dataclass(frozen=True)
class ManagedModelResult:
    outcome: RouteOutcome
    input_fingerprint: str
    cache_hit: bool = False
    idempotent_replay: bool = False


@dataclass(frozen=True)
class _OperationContext:
    operation_id: str
    session_key: str
    input_fingerprint: str
    prompt_version: str
    schema_version: str


class DatabaseDispatchLedger(DispatchLedger):
    """Atomic durable session dispatch reservation backed by SQLite."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def reserve(self, session_id: str, limit: int) -> bool:
        counter = SessionDispatchCounter
        statement = (
            sqlite_insert(counter)
            .values(session_key=session_id, dispatch_count=1)
            .on_conflict_do_update(
                index_elements=[counter.session_key],
                set_={
                    "dispatch_count": counter.dispatch_count + 1,
                    "updated_at": utc_now(),
                },
                where=counter.dispatch_count < limit,
            )
            .returning(counter.dispatch_count)
        )
        async with self._session_factory() as session, session.begin():
            reserved = (await session.execute(statement)).scalar_one_or_none()
        return reserved is not None

    async def count(self, session_id: str) -> int:
        async with self._session_factory() as session:
            return int(
                await session.scalar(
                    select(SessionDispatchCounter.dispatch_count).where(
                        SessionDispatchCounter.session_key == session_id
                    )
                )
                or 0
            )


class LLMUsageManager(ModelDispatcher):
    """The application service that owns every model adapter dispatch."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        candidates: tuple[RouteCandidate, ...] | list[RouteCandidate],
        adapters: dict[tuple[str, str], Any],
        *,
        policy: RouterPolicy | None = None,
        cache_enabled: bool | None = None,
        app_settings: Settings | None = None,
        monotonic: Any = time.monotonic,
    ) -> None:
        self._session_factory = session_factory
        self._adapters = adapters
        self._policy = policy or RouterPolicy.from_settings(app_settings or settings)
        self._cache_enabled = (
            cache_enabled
            if cache_enabled is not None
            else (app_settings or settings).llm_exact_cache_enabled
        )
        self._monotonic = monotonic
        self._operation_context: ContextVar[_OperationContext | None] = ContextVar(
            f"llm_operation_context_{id(self)}", default=None
        )
        self._ledger = DatabaseDispatchLedger(session_factory)
        routable_candidates = [
            candidate for candidate in candidates if candidate.candidate_id in adapters
        ]
        self._router = ModelRouter(
            routable_candidates,
            self,
            policy=self._policy,
            ledger=self._ledger,
            clock=monotonic,
        )

    async def execute(
        self,
        task: EligibleTask,
        request: ModelRequest,
        *,
        session_key: str,
        idempotency_key: str,
        prompt_version: str = "v1",
        schema_version: str = "v1",
        source_freshness_key: str | None = None,
    ) -> ManagedModelResult:
        if not session_key or len(session_key) > 160:
            raise ValueError("session key must contain 1 to 160 characters")
        if not idempotency_key or len(idempotency_key) > 160:
            raise ValueError("idempotency key must contain 1 to 160 characters")
        input_fingerprint = self._fingerprint(
            task,
            request,
            prompt_version,
            schema_version,
            source_freshness_key,
        )
        operation_id, existing_result = await self._open_operation(
            session_key, idempotency_key, input_fingerprint
        )
        if existing_result is not None:
            return ManagedModelResult(
                outcome=self._decode_outcome(
                    existing_result["outcome"], request.output_model
                ),
                input_fingerprint=input_fingerprint,
                cache_hit=bool(existing_result.get("cache_hit", False)),
                idempotent_replay=True,
            )

        context = _OperationContext(
            operation_id=operation_id,
            session_key=session_key,
            input_fingerprint=input_fingerprint,
            prompt_version=prompt_version,
            schema_version=schema_version,
        )
        if self._cache_enabled:
            cached = await self._get_cached(input_fingerprint)
            if cached is not None:
                cached_outcome = self._decode_outcome(
                    cached["outcome"], request.output_model
                )
                cached_outcome = replace(
                    cached_outcome,
                    session_dispatch_count=await self._ledger.count(session_key),
                )
                result = ManagedModelResult(
                    outcome=cached_outcome,
                    input_fingerprint=input_fingerprint,
                    cache_hit=True,
                )
                await self._finish_operation(operation_id, "completed", result)
                return result

        token = self._operation_context.set(context)
        try:
            outcome = await self._router.complete(
                task,
                request,
                session_id=session_key,
            )
        except Exception:
            await self._finish_operation(operation_id, "failed", None)
            raise
        finally:
            self._operation_context.reset(token)

        result = ManagedModelResult(outcome, input_fingerprint)
        status = "completed" if outcome.status == RouteStatus.COMPLETED else "paused"
        await self._finish_operation(operation_id, status, result)
        if self._cache_enabled and outcome.status == RouteStatus.COMPLETED:
            await self._save_cached(
                result,
                input_fingerprint,
                prompt_version,
                schema_version,
                source_freshness_key,
            )
        return result

    async def dispatch(
        self, candidate: RouteCandidate, request: ModelRequest
    ) -> ModelResponse:
        context = self._operation_context.get()
        if context is None:
            raise RuntimeError(
                "model adapters may only be dispatched inside LLMUsageManager"
            )
        adapter = self._adapters.get(candidate.candidate_id)
        if adapter is None:
            raise ProviderFailure(
                ProviderErrorKind.UNSUPPORTED,
                "No adapter is registered for the selected model",
            )

        attempt_number = await self._next_attempt_number(context.operation_id)
        call_id = await self._record_start(context, candidate, attempt_number)
        started = self._monotonic()
        try:
            response = await adapter.complete(request)
            if (response.provider_id, response.model_id) != candidate.candidate_id:
                raise ProviderFailure(
                    ProviderErrorKind.INVALID_OUTPUT,
                    "Provider response provenance did not match the selected model",
                )
            if request.output_model is not None:
                response = self._validate_structured_output(
                    response, request.output_model
                )
            response = replace(response, account_group=candidate.account_group)
        except ProviderFailure as failure:
            await self._record_failure(
                call_id,
                failure,
                elapsed_ms=self._elapsed_ms(started),
            )
            raise
        except Exception:  # noqa: BLE001 - sanitize unknown adapter failures before persistence.
            failure = ProviderFailure(ProviderErrorKind.SERVER, "Model adapter failed")
            await self._record_failure(
                call_id,
                failure,
                elapsed_ms=self._elapsed_ms(started),
            )
            raise failure from None

        await self._record_success(
            call_id, response, elapsed_ms=self._elapsed_ms(started)
        )
        return response

    def _fingerprint(
        self,
        task: EligibleTask,
        request: ModelRequest,
        prompt_version: str,
        schema_version: str,
        source_freshness_key: str | None,
    ) -> str:
        output_schema = (
            request.output_model.model_json_schema()
            if request.output_model is not None
            else None
        )
        pool = [
            {
                "provider_id": candidate.provider_id,
                "model_id": candidate.model_id,
                "protocol": candidate.protocol,
                "account_group": candidate.account_group,
                "priority": candidate.priority,
                "capabilities": sorted(item.value for item in candidate.capabilities),
                "eligible_tasks": sorted(
                    item.value for item in candidate.eligible_tasks
                ),
            }
            for candidate in sorted(
                self._router.eligible_candidates(task, request.required_capabilities),
                key=lambda item: (item.priority, item.provider_id, item.model_id),
            )
        ]
        canonical = {
            "task": task.value,
            "request": {
                "messages": [
                    message.model_dump(mode="json") for message in request.messages
                ],
                "required_capabilities": sorted(
                    item.value for item in request.required_capabilities
                ),
                "output_schema": output_schema,
                "tools": [tool.model_dump(mode="json") for tool in request.tools],
                "max_output_tokens": request.max_output_tokens,
                "temperature": request.temperature,
            },
            "prompt_version": prompt_version,
            "schema_version": schema_version,
            "source_freshness_key": source_freshness_key,
            "eligible_model_pool": pool,
        }
        encoded = json.dumps(
            canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    async def _open_operation(
        self, session_key: str, idempotency_key: str, input_hash: str
    ) -> tuple[str, dict[str, Any] | None]:
        async with self._session_factory() as session:
            existing = await session.scalar(
                select(LlmOperation).where(
                    LlmOperation.session_key == session_key,
                    LlmOperation.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                if existing.input_hash != input_hash:
                    raise LLMUsageConflict(
                        "Idempotency key was already used with different model inputs"
                    )
                if existing.result_snapshot is None:
                    raise LLMOperationInProgress(
                        "The model operation is already in progress"
                    )
                return existing.id, existing.result_snapshot

            operation = LlmOperation(
                session_key=session_key,
                idempotency_key=idempotency_key,
                input_hash=input_hash,
                status="running",
            )
            session.add(operation)
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                existing = await session.scalar(
                    select(LlmOperation).where(
                        LlmOperation.session_key == session_key,
                        LlmOperation.idempotency_key == idempotency_key,
                    )
                )
                if existing is None:
                    raise
                if existing.input_hash != input_hash:
                    raise LLMUsageConflict(
                        "Idempotency key was already used with different model inputs"
                    ) from None
                if existing.result_snapshot is None:
                    raise LLMOperationInProgress(
                        "The model operation is already in progress"
                    ) from None
                return existing.id, existing.result_snapshot
            await session.refresh(operation)
            return operation.id, None

    async def _get_cached(self, identity: str) -> dict[str, Any] | None:
        async with self._session_factory() as session:
            artifact = await session.scalar(
                select(Artifact).where(Artifact.cache_identity == identity)
            )
            if artifact is None:
                return None
            if artifact.expires_at is not None:
                expiry = artifact.expires_at
                if expiry.tzinfo is None:
                    expiry = expiry.replace(tzinfo=UTC)
                if expiry <= datetime.now(UTC):
                    return None
            return artifact.payload

    async def _save_cached(
        self,
        result: ManagedModelResult,
        identity: str,
        prompt_version: str,
        schema_version: str,
        source_freshness_key: str | None,
    ) -> None:
        async with self._session_factory() as session:
            session.add(
                Artifact(
                    artifact_type="llm_response",
                    cache_identity=identity,
                    input_hash=identity,
                    prompt_version=prompt_version,
                    schema_version=schema_version,
                    payload={
                        "outcome": self._encode_outcome(result.outcome),
                        "cache_hit": False,
                        "input_fingerprint": identity,
                        "source_freshness_hash": hashlib.sha256(
                            source_freshness_key.encode("utf-8")
                        ).hexdigest()
                        if source_freshness_key is not None
                        else None,
                    },
                    expires_at=None,
                )
            )
            try:
                await session.commit()
            except IntegrityError:
                # Another identical operation won the unique-key race; preserve its artifact.
                await session.rollback()

    async def _finish_operation(
        self,
        operation_id: str,
        status: str,
        result: ManagedModelResult | None,
    ) -> None:
        snapshot = None
        if result is not None:
            snapshot = {
                "outcome": self._encode_outcome(result.outcome),
                "cache_hit": result.cache_hit,
                "input_fingerprint": result.input_fingerprint,
            }
        async with self._session_factory() as session:
            operation = await session.get(LlmOperation, operation_id)
            if operation is None:
                return
            operation.status = status
            operation.result_snapshot = snapshot
            await session.commit()

    async def _next_attempt_number(self, operation_id: str) -> int:
        async with self._session_factory() as session:
            count = await session.scalar(
                select(func.count(LlmCall.id)).where(
                    LlmCall.operation_id == operation_id
                )
            )
            return int(count or 0) + 1

    async def _record_start(
        self, context: _OperationContext, candidate: RouteCandidate, attempt_number: int
    ) -> str:
        async with self._session_factory() as session:
            call = LlmCall(
                operation_id=context.operation_id,
                attempt_number=attempt_number,
                provider=candidate.provider_id,
                model=candidate.model_id,
                account_group=candidate.account_group,
                outcome="started",
                input_hash=context.input_fingerprint,
                prompt_version=context.prompt_version,
                schema_version=context.schema_version,
            )
            session.add(call)
            await session.commit()
            await session.refresh(call)
            return call.id

    async def _record_failure(
        self,
        call_id: str,
        failure: ProviderFailure,
        *,
        elapsed_ms: int,
    ) -> None:
        async with self._session_factory() as session:
            call = await session.get(LlmCall, call_id)
            if call is None:
                return
            call.outcome = "failed"
            call.error_kind = failure.kind.value
            call.latency_ms = elapsed_ms
            await session.commit()

    async def _record_success(
        self, call_id: str, response: ModelResponse, *, elapsed_ms: int
    ) -> None:
        usage = {
            key: value
            for key, value in {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            }.items()
            if value is not None
        }
        async with self._session_factory() as session:
            call = await session.get(LlmCall, call_id)
            if call is None:
                return
            call.outcome = "succeeded"
            call.latency_ms = elapsed_ms
            call.usage = usage
            await session.commit()

    def _validate_structured_output(
        self, response: ModelResponse, output_model: type[BaseModel]
    ) -> ModelResponse:
        try:
            if response.structured_output is not None:
                validated = output_model.model_validate(
                    response.structured_output.model_dump()
                )
            elif response.content is not None:
                validated = output_model.model_validate_json(response.content)
            else:
                raise ValueError("missing structured output")
        except (ValidationError, ValueError, TypeError):
            raise ProviderFailure(
                ProviderErrorKind.INVALID_OUTPUT,
                "Provider output did not match the required schema",
            ) from None
        return replace(response, structured_output=validated)

    def _elapsed_ms(self, started_at: float) -> int:
        return max(0, round((self._monotonic() - started_at) * 1000))

    @staticmethod
    def _encode_outcome(outcome: RouteOutcome) -> dict[str, Any]:
        response = outcome.response
        return {
            "status": outcome.status.value,
            "pause_reason": outcome.pause_reason.value
            if outcome.pause_reason
            else None,
            "response": (
                {
                    "provider_id": response.provider_id,
                    "model_id": response.model_id,
                    "account_group": response.account_group,
                    "content": response.content,
                    "structured_output": response.structured_output.model_dump(
                        mode="json"
                    )
                    if response.structured_output is not None
                    else None,
                    "tool_calls": [
                        call.model_dump(mode="json") for call in response.tool_calls
                    ],
                    "finish_reason": response.finish_reason,
                    "usage": {
                        "input_tokens": response.usage.input_tokens,
                        "output_tokens": response.usage.output_tokens,
                    },
                }
                if response is not None
                else None
            ),
            "attempts": [
                {
                    "provider_id": attempt.provider_id,
                    "model_id": attempt.model_id,
                    "status": attempt.status,
                    "error_kind": attempt.error_kind.value
                    if attempt.error_kind
                    else None,
                    "http_status": attempt.http_status,
                    "retry_after_seconds": attempt.retry_after_seconds,
                }
                for attempt in outcome.attempts
            ],
            "session_dispatch_count": outcome.session_dispatch_count,
        }

    @staticmethod
    def _decode_outcome(
        data: dict[str, Any], output_model: type[BaseModel] | None
    ) -> RouteOutcome:
        response_data = data.get("response")
        response = None
        if response_data is not None:
            structured_output = response_data.get("structured_output")
            response = ModelResponse(
                provider_id=response_data["provider_id"],
                model_id=response_data["model_id"],
                content=response_data.get("content"),
                account_group=response_data.get("account_group"),
                structured_output=(
                    output_model.model_validate(structured_output)
                    if output_model is not None and structured_output is not None
                    else None
                ),
                tool_calls=tuple(
                    ToolCall.model_validate(item)
                    for item in response_data.get("tool_calls", [])
                ),
                finish_reason=response_data.get("finish_reason"),
                usage=ModelUsage(**response_data.get("usage", {})),
            )
        attempts = tuple(
            DispatchAttempt(
                provider_id=item["provider_id"],
                model_id=item["model_id"],
                status=item["status"],
                error_kind=ProviderErrorKind(item["error_kind"])
                if item.get("error_kind")
                else None,
                http_status=item.get("http_status"),
                retry_after_seconds=item.get("retry_after_seconds"),
            )
            for item in data.get("attempts", [])
        )
        return RouteOutcome(
            status=RouteStatus(data["status"]),
            response=response,
            pause_reason=PauseReason(data["pause_reason"])
            if data.get("pause_reason")
            else None,
            attempts=attempts,
            session_dispatch_count=int(data.get("session_dispatch_count", 0)),
        )
