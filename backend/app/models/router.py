"""Bounded clockwise model selection and normalized failover policy.

Dispatch is delegated to an injected one-shot port. The application-level
LLMUsageManager will own that port when it is introduced in Phase 8.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from app.core.settings import Settings
from app.models.contracts import (
    Capability,
    ModelRequest,
    ModelResponse,
    ProviderErrorKind,
    ProviderFailure,
)
from app.models.registry import EligibleTask, ProviderRegistry

CandidateId = tuple[str, str]


@dataclass(frozen=True)
class RouteCandidate:
    provider_id: str
    model_id: str
    protocol: str
    account_group: str
    priority: int
    enabled: bool
    key_present: bool
    capabilities: frozenset[Capability]
    eligible_tasks: frozenset[EligibleTask]

    @property
    def candidate_id(self) -> CandidateId:
        return (self.provider_id, self.model_id)


class ModelDispatcher(Protocol):
    async def dispatch(
        self, candidate: RouteCandidate, request: ModelRequest
    ) -> ModelResponse: ...


class RouteStatus(StrEnum):
    COMPLETED = "completed"
    PAUSED = "paused"


class PauseReason(StrEnum):
    NO_ELIGIBLE_MODEL = "no_eligible_model"
    OPERATION_BUDGET_EXHAUSTED = "operation_budget_exhausted"
    SESSION_BUDGET_EXHAUSTED = "session_budget_exhausted"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    INVALID_REQUEST = "invalid_request"
    ALL_CANDIDATES_FAILED = "all_candidates_failed"


@dataclass(frozen=True)
class RouterPolicy:
    max_dispatches_per_operation: int = 6
    max_dispatches_per_session: int = 25
    operation_timeout_seconds: float = 120.0
    default_rate_limit_cooldown_seconds: float = 60.0
    circuit_failure_threshold: int = 3
    circuit_cooldown_seconds: float = 30.0

    @classmethod
    def from_settings(cls, settings: Settings) -> RouterPolicy:
        """Build the policy from validated application settings."""
        return cls(
            max_dispatches_per_operation=settings.llm_max_dispatches_per_operation,
            max_dispatches_per_session=settings.llm_max_dispatches_per_session,
            operation_timeout_seconds=settings.llm_operation_timeout_seconds,
        )

    def __post_init__(self) -> None:
        if self.max_dispatches_per_operation < 1:
            raise ValueError("operation dispatch limit must be positive")
        if self.max_dispatches_per_session < 1:
            raise ValueError("session dispatch limit must be positive")
        if self.operation_timeout_seconds <= 0:
            raise ValueError("operation deadline must be positive")
        if self.default_rate_limit_cooldown_seconds < 0:
            raise ValueError("rate-limit cooldown cannot be negative")
        if self.circuit_failure_threshold < 1:
            raise ValueError("circuit threshold must be positive")
        if self.circuit_cooldown_seconds <= 0:
            raise ValueError("circuit cooldown must be positive")


@dataclass
class DispatchLedger:
    """Atomic in-process dispatch caps; durable accounting arrives in Phase 8."""

    _counts: dict[str, int] = field(default_factory=dict)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def reserve(self, session_id: str, limit: int) -> bool:
        async with self._lock:
            used = self._counts.get(session_id, 0)
            if used >= limit:
                return False
            self._counts[session_id] = used + 1
            return True

    async def count(self, session_id: str) -> int:
        async with self._lock:
            return self._counts.get(session_id, 0)


@dataclass(frozen=True)
class DispatchAttempt:
    provider_id: str
    model_id: str
    status: str
    error_kind: ProviderErrorKind | None = None
    http_status: int | None = None
    retry_after_seconds: float | None = None


@dataclass(frozen=True)
class RouteOutcome:
    status: RouteStatus
    response: ModelResponse | None
    pause_reason: PauseReason | None
    attempts: tuple[DispatchAttempt, ...]
    session_dispatch_count: int


def candidates_from_registry(
    registry: ProviderRegistry, key_presence: Mapping[str, bool]
) -> tuple[RouteCandidate, ...]:
    """Build routing entries from validated config and secret-presence booleans."""
    candidates: list[RouteCandidate] = []
    for provider in registry.providers:
        for model in provider.models:
            candidates.append(
                RouteCandidate(
                    provider_id=provider.provider_id,
                    model_id=model.model_id,
                    protocol=provider.protocol,
                    account_group=provider.account_group,
                    priority=model.priority
                    if model.priority is not None
                    else provider.priority,
                    enabled=model.enabled,
                    key_present=key_presence.get(provider.api_key_env, False),
                    capabilities=model.capabilities,
                    eligible_tasks=model.eligible_tasks,
                )
            )
    return tuple(candidates)


class ModelRouter:
    def __init__(
        self,
        candidates: Iterable[RouteCandidate],
        dispatcher: ModelDispatcher,
        *,
        policy: RouterPolicy | None = None,
        ledger: DispatchLedger | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._candidates = tuple(candidates)
        self._dispatcher = dispatcher
        self._policy = policy or RouterPolicy()
        self._ledger = ledger or DispatchLedger()
        self._clock = clock
        self._selection_lock = asyncio.Lock()
        self._cursor: dict[str, int] = {}
        self._cooldown_until: dict[CandidateId, float] = {}
        self._circuit_until: dict[CandidateId, float] = {}
        self._consecutive_failures: dict[CandidateId, int] = {}

    async def complete(
        self,
        task: EligibleTask,
        request: ModelRequest,
        *,
        session_id: str,
        timeout_seconds: float | None = None,
    ) -> RouteOutcome:
        candidates = self._eligible_candidates(task, request.required_capabilities)
        if not candidates:
            return await self._paused(PauseReason.NO_ELIGIBLE_MODEL, (), session_id)
        if timeout_seconds is not None and timeout_seconds <= 0:
            raise ValueError("operation timeout must be positive")

        pool_key = self._pool_key(task, request.required_capabilities)
        start = self._clock()
        timeout = min(
            timeout_seconds
            if timeout_seconds is not None
            else self._policy.operation_timeout_seconds,
            self._policy.operation_timeout_seconds,
        )
        deadline = start + timeout
        attempts: list[DispatchAttempt] = []
        tried: set[CandidateId] = set()
        blocked_accounts: set[str] = set()
        blocked_candidates: set[CandidateId] = set()

        while True:
            if len(attempts) >= self._policy.max_dispatches_per_operation:
                return await self._paused(
                    PauseReason.OPERATION_BUDGET_EXHAUSTED, attempts, session_id
                )
            remaining = deadline - self._clock()
            if remaining <= 0:
                return await self._paused(
                    PauseReason.DEADLINE_EXCEEDED, attempts, session_id
                )
            async with self._selection_lock:
                candidate, index = self._next_candidate(
                    candidates,
                    pool_key,
                    tried,
                    blocked_accounts,
                    blocked_candidates,
                )
                if candidate is None:
                    reason = (
                        PauseReason.ALL_CANDIDATES_FAILED
                        if attempts
                        else PauseReason.NO_ELIGIBLE_MODEL
                    )
                    return await self._paused(reason, attempts, session_id)
                if not await self._ledger.reserve(
                    session_id, self._policy.max_dispatches_per_session
                ):
                    return await self._paused(
                        PauseReason.SESSION_BUDGET_EXHAUSTED, attempts, session_id
                    )
                self._cursor[pool_key] = index
                tried.add(candidate.candidate_id)
            try:
                async with asyncio.timeout(remaining):
                    response = await self._dispatcher.dispatch(candidate, request)
                if (response.provider_id, response.model_id) != candidate.candidate_id:
                    raise ProviderFailure(
                        ProviderErrorKind.INVALID_OUTPUT,
                        "Provider response provenance did not match the selected model",
                    )
            except TimeoutError:
                failure = ProviderFailure(
                    ProviderErrorKind.TIMEOUT, "Model operation deadline exceeded"
                )
            except ProviderFailure as exc:
                failure = exc
            else:
                self._consecutive_failures[candidate.candidate_id] = 0
                self._cooldown_until.pop(candidate.candidate_id, None)
                self._circuit_until.pop(candidate.candidate_id, None)
                attempts.append(
                    DispatchAttempt(
                        provider_id=candidate.provider_id,
                        model_id=candidate.model_id,
                        status="succeeded",
                    )
                )
                return RouteOutcome(
                    status=RouteStatus.COMPLETED,
                    response=response,
                    pause_reason=None,
                    attempts=tuple(attempts),
                    session_dispatch_count=await self._ledger.count(session_id),
                )

            attempts.append(
                DispatchAttempt(
                    provider_id=candidate.provider_id,
                    model_id=candidate.model_id,
                    status="failed",
                    error_kind=failure.kind,
                    http_status=failure.status_code,
                    retry_after_seconds=failure.retry_after_seconds,
                )
            )
            self._apply_failure_policy(
                candidate, failure, blocked_accounts, blocked_candidates
            )
            if failure.kind == ProviderErrorKind.INVALID_REQUEST:
                return await self._paused(
                    PauseReason.INVALID_REQUEST, attempts, session_id
                )

    def _eligible_candidates(
        self,
        task: EligibleTask,
        required_capabilities: frozenset[Capability],
    ) -> list[RouteCandidate]:
        eligible = [
            candidate
            for candidate in self._candidates
            if candidate.enabled
            and candidate.key_present
            and candidate.protocol == "openai_compatible"
            and task in candidate.eligible_tasks
            and required_capabilities.issubset(candidate.capabilities)
        ]
        return sorted(
            eligible, key=lambda item: (item.priority, item.provider_id, item.model_id)
        )

    def eligible_candidates(
        self,
        task: EligibleTask,
        required_capabilities: frozenset[Capability],
    ) -> tuple[RouteCandidate, ...]:
        return tuple(self._eligible_candidates(task, required_capabilities))

    def _next_candidate(
        self,
        candidates: list[RouteCandidate],
        pool_key: str,
        tried: set[CandidateId],
        blocked_accounts: set[str],
        blocked_candidates: set[CandidateId],
    ) -> tuple[RouteCandidate | None, int]:
        if not candidates:
            return None, -1
        start_index = self._cursor.get(pool_key, -1)
        now = self._clock()
        for offset in range(1, len(candidates) + 1):
            index = (start_index + offset) % len(candidates)
            candidate = candidates[index]
            cid = candidate.candidate_id
            if cid in tried or cid in blocked_candidates:
                continue
            if candidate.account_group in blocked_accounts:
                continue
            if self._cooldown_until.get(cid, 0) > now:
                continue
            if self._circuit_until.get(cid, 0) > now:
                continue
            return candidate, index
        return None, -1

    def _apply_failure_policy(
        self,
        candidate: RouteCandidate,
        failure: ProviderFailure,
        blocked_accounts: set[str],
        blocked_candidates: set[CandidateId],
    ) -> None:
        cid = candidate.candidate_id
        if failure.kind == ProviderErrorKind.RATE_LIMIT:
            cooldown = (
                failure.retry_after_seconds
                if failure.retry_after_seconds is not None
                else self._policy.default_rate_limit_cooldown_seconds
            )
            self._cooldown_until[cid] = self._clock() + cooldown
        elif failure.kind in {
            ProviderErrorKind.QUOTA_EXHAUSTED,
            ProviderErrorKind.AUTHENTICATION,
        }:
            blocked_accounts.add(candidate.account_group)
        elif failure.kind in {
            ProviderErrorKind.MODEL_NOT_FOUND,
            ProviderErrorKind.UNSUPPORTED,
        }:
            blocked_candidates.add(cid)
        elif failure.kind in {
            ProviderErrorKind.TIMEOUT,
            ProviderErrorKind.CONNECTION,
            ProviderErrorKind.SERVER,
            ProviderErrorKind.INVALID_OUTPUT,
        }:
            failures = self._consecutive_failures.get(cid, 0) + 1
            self._consecutive_failures[cid] = failures
            if failures >= self._policy.circuit_failure_threshold:
                self._circuit_until[cid] = (
                    self._clock() + self._policy.circuit_cooldown_seconds
                )

    def _pool_key(self, task: EligibleTask, capabilities: frozenset[Capability]) -> str:
        return f"{task.value}|{','.join(sorted(item.value for item in capabilities))}"

    async def _paused(
        self,
        reason: PauseReason,
        attempts: Iterable[DispatchAttempt],
        session_id: str,
    ) -> RouteOutcome:
        return RouteOutcome(
            status=RouteStatus.PAUSED,
            response=None,
            pause_reason=reason,
            attempts=tuple(attempts),
            session_dispatch_count=await self._ledger.count(session_id),
        )
