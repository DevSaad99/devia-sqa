from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from functools import wraps

from app.core.settings import settings
from app.models.contracts import (
    Capability,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ProviderErrorKind,
    ProviderFailure,
)
from app.models.registry import EligibleTask, ProviderRegistry
from app.models.router import (
    DispatchLedger,
    ModelRouter,
    PauseReason,
    RouteCandidate,
    RouterPolicy,
    RouteStatus,
    candidates_from_registry,
)


def async_test[T](function: Callable[..., Awaitable[T]]) -> Callable[..., T]:
    @wraps(function)
    def run(*args: object, **kwargs: object) -> T:
        return asyncio.run(function(*args, **kwargs))

    return run


def candidate(
    provider_id: str,
    *,
    model_id: str = "model",
    priority: int = 1,
    account: str | None = None,
    enabled: bool = True,
    key_present: bool = True,
    capabilities: frozenset[Capability] | None = None,
    tasks: frozenset[EligibleTask] | None = None,
) -> RouteCandidate:
    return RouteCandidate(
        provider_id=provider_id,
        model_id=model_id,
        protocol="openai_compatible",
        account_group=account or f"{provider_id}-account",
        priority=priority,
        enabled=enabled,
        key_present=key_present,
        capabilities=capabilities or frozenset({Capability.CHAT}),
        eligible_tasks=tasks or frozenset({EligibleTask.ANALYSIS}),
    )


def response_for(item: RouteCandidate) -> ModelResponse:
    return ModelResponse(
        provider_id=item.provider_id,
        model_id=item.model_id,
        content=f"from {item.provider_id}",
    )


class FakeDispatcher:
    def __init__(
        self, outcomes: dict[str, list[ModelResponse | ProviderFailure]]
    ) -> None:
        self.outcomes = defaultdict(
            deque, {key: deque(value) for key, value in outcomes.items()}
        )
        self.calls: list[str] = []

    async def dispatch(
        self, selected: RouteCandidate, _: ModelRequest
    ) -> ModelResponse:
        self.calls.append(selected.provider_id)
        result = self.outcomes[selected.provider_id].popleft()
        if isinstance(result, ProviderFailure):
            raise result
        return result


class MutableClock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value


def chat_request(
    required: frozenset[Capability] = frozenset({Capability.CHAT}),
) -> ModelRequest:
    return ModelRequest(
        messages=[ModelMessage(role="user", content="test")],
        required_capabilities=required,
    )


def test_router_policy_uses_configured_operation_and_session_limits() -> None:
    policy = RouterPolicy.from_settings(settings)
    assert (
        policy.max_dispatches_per_operation == settings.llm_max_dispatches_per_operation
    )
    assert policy.max_dispatches_per_session == settings.llm_max_dispatches_per_session
    assert policy.operation_timeout_seconds == settings.llm_operation_timeout_seconds


@async_test
async def test_429_fails_over_clockwise_and_counts_both_dispatches() -> None:
    first, second = candidate("A"), candidate("B", priority=2)
    dispatcher = FakeDispatcher(
        {
            "A": [
                ProviderFailure(
                    ProviderErrorKind.RATE_LIMIT,
                    "limited",
                    status_code=429,
                    retry_after_seconds=10,
                )
            ],
            "B": [response_for(second)],
        }
    )
    ledger = DispatchLedger()
    router = ModelRouter([first, second], dispatcher, ledger=ledger)

    outcome = await router.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="session-a"
    )

    assert dispatcher.calls == ["A", "B"]
    assert outcome.status == RouteStatus.COMPLETED
    assert outcome.response == response_for(second)
    assert [attempt.error_kind for attempt in outcome.attempts] == [
        ProviderErrorKind.RATE_LIMIT,
        None,
    ]
    assert outcome.session_dispatch_count == 2
    assert await ledger.count("session-a") == 2


@async_test
async def test_cursor_rotates_after_success_and_rate_limit_cooldown_is_persistent() -> (
    None
):
    first, second = candidate("A"), candidate("B", priority=2)
    dispatcher = FakeDispatcher(
        {
            "A": [
                response_for(first),
                ProviderFailure(
                    ProviderErrorKind.RATE_LIMIT,
                    "limited",
                    retry_after_seconds=20,
                ),
            ],
            "B": [response_for(second), response_for(second), response_for(second)],
        }
    )
    router = ModelRouter([first, second], dispatcher)

    await router.complete(EligibleTask.ANALYSIS, chat_request(), session_id="cursor")
    await router.complete(EligibleTask.ANALYSIS, chat_request(), session_id="cursor")
    await router.complete(EligibleTask.ANALYSIS, chat_request(), session_id="cursor")
    await router.complete(EligibleTask.ANALYSIS, chat_request(), session_id="cursor")

    assert dispatcher.calls == ["A", "B", "A", "B", "B"]


@async_test
async def test_exhaustion_pauses_and_operation_budget_counts_failures() -> None:
    first, second = candidate("A"), candidate("B", priority=2)
    failure = ProviderFailure(ProviderErrorKind.SERVER, "provider failed")
    dispatcher = FakeDispatcher({"A": [failure], "B": [failure]})
    router = ModelRouter(
        [first, second],
        dispatcher,
        policy=RouterPolicy(max_dispatches_per_operation=1),
    )

    outcome = await router.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="limited-operation"
    )

    assert outcome.status == RouteStatus.PAUSED
    assert outcome.pause_reason == PauseReason.OPERATION_BUDGET_EXHAUSTED
    assert len(outcome.attempts) == 1
    assert outcome.session_dispatch_count == 1
    assert dispatcher.calls == ["A"]


@async_test
async def test_account_quota_skips_models_in_same_account_group() -> None:
    first = candidate("A", priority=1, account="shared-account")
    sibling = candidate("A", model_id="other", priority=2, account="shared-account")
    independent = candidate("B", priority=3, account="other-account")
    dispatcher = FakeDispatcher(
        {
            "A": [
                ProviderFailure(ProviderErrorKind.QUOTA_EXHAUSTED, "quota exhausted")
            ],
            "B": [response_for(independent)],
        }
    )
    router = ModelRouter([first, sibling, independent], dispatcher)

    outcome = await router.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="quota"
    )

    assert dispatcher.calls == ["A", "B"]
    assert outcome.status == RouteStatus.COMPLETED
    assert outcome.session_dispatch_count == 2


@async_test
async def test_task_capability_and_missing_key_filter_before_dispatch() -> None:
    unavailable = candidate("no-key", key_present=False)
    wrong_capability = candidate("no-json", capabilities=frozenset({Capability.CHAT}))
    wrong_task = candidate("other-task", tasks=frozenset({EligibleTask.DEBATE}))
    dispatcher = FakeDispatcher({})
    router = ModelRouter([unavailable, wrong_capability, wrong_task], dispatcher)

    outcome = await router.complete(
        EligibleTask.ANALYSIS,
        chat_request(frozenset({Capability.CHAT, Capability.JSON_SCHEMA})),
        session_id="no-compatible-model",
    )

    assert outcome.status == RouteStatus.PAUSED
    assert outcome.pause_reason == PauseReason.NO_ELIGIBLE_MODEL
    assert outcome.attempts == ()
    assert dispatcher.calls == []


@async_test
async def test_invalid_request_stops_without_sending_to_another_provider() -> None:
    first, second = candidate("A"), candidate("B", priority=2)
    dispatcher = FakeDispatcher(
        {
            "A": [ProviderFailure(ProviderErrorKind.INVALID_REQUEST, "bad request")],
            "B": [response_for(second)],
        }
    )
    router = ModelRouter([first, second], dispatcher)

    outcome = await router.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="invalid-request"
    )

    assert outcome.status == RouteStatus.PAUSED
    assert outcome.pause_reason == PauseReason.INVALID_REQUEST
    assert dispatcher.calls == ["A"]
    assert outcome.session_dispatch_count == 1


@async_test
async def test_session_budget_is_shared_across_operations() -> None:
    only = candidate("A")
    dispatcher = FakeDispatcher({"A": [response_for(only)]})
    router = ModelRouter(
        [only],
        dispatcher,
        policy=RouterPolicy(max_dispatches_per_session=1),
    )

    first = await router.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="same-session"
    )
    second = await router.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="same-session"
    )

    assert first.status == RouteStatus.COMPLETED
    assert second.pause_reason == PauseReason.SESSION_BUDGET_EXHAUSTED
    assert second.attempts == ()
    assert dispatcher.calls == ["A"]


@async_test
async def test_registry_builds_candidates_and_missing_key_removes_eligibility() -> None:
    registry = ProviderRegistry.from_json(
        '[{"provider_id":"A","protocol":"openai_compatible",'
        '"base_url":"https://api.example.com/v1","api_key_env":"KEY_A",'
        '"account_group":"acct-a","priority":4,"models":[{"model_id":"m-a",'
        '"enabled":true,"capabilities":["chat"],"eligible_tasks":["analysis"]}]}]',
        allow_local=False,
    )
    candidates = candidates_from_registry(registry, {"KEY_A": False})

    assert candidates[0].priority == 4
    assert candidates[0].key_present is False
    router = ModelRouter(candidates, FakeDispatcher({}))
    outcome = await router.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="registry"
    )
    assert outcome.pause_reason == PauseReason.NO_ELIGIBLE_MODEL


@async_test
async def test_operation_deadline_and_circuit_breaker_bound_dispatches() -> None:
    only = candidate("A")

    class SlowDispatcher:
        async def dispatch(self, _: RouteCandidate, __: ModelRequest) -> ModelResponse:
            await asyncio.sleep(0.05)
            return response_for(only)

    deadline_router = ModelRouter(
        [only],
        SlowDispatcher(),
        policy=RouterPolicy(operation_timeout_seconds=0.005),
    )
    deadline = await deadline_router.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="deadline"
    )
    assert deadline.pause_reason == PauseReason.DEADLINE_EXCEEDED
    assert len(deadline.attempts) == 1
    assert deadline.attempts[0].error_kind == ProviderErrorKind.TIMEOUT

    clock = MutableClock()
    failure = ProviderFailure(ProviderErrorKind.SERVER, "server error")
    dispatcher = FakeDispatcher({"A": [failure, failure, failure, response_for(only)]})
    breaker = ModelRouter(
        [only],
        dispatcher,
        policy=RouterPolicy(circuit_failure_threshold=3, circuit_cooldown_seconds=5),
        clock=clock,
    )
    for index in range(3):
        outcome = await breaker.complete(
            EligibleTask.ANALYSIS, chat_request(), session_id=f"circuit-{index}"
        )
        assert outcome.pause_reason == PauseReason.ALL_CANDIDATES_FAILED
    opened = await breaker.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="circuit-open"
    )
    assert opened.pause_reason == PauseReason.NO_ELIGIBLE_MODEL
    assert dispatcher.calls == ["A", "A", "A"]
    clock.value += 6
    recovered = await breaker.complete(
        EligibleTask.ANALYSIS, chat_request(), session_id="circuit-recovered"
    )
    assert recovered.status == RouteStatus.COMPLETED
