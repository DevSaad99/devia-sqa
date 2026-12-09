"""Deterministic model adapter for tests and local UI development."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from app.models.contracts import ModelRequest, ModelResponse, ProviderFailure


class MockModelAdapter:
    def __init__(self, outcomes: Iterable[ModelResponse | ProviderFailure]) -> None:
        self._outcomes = deque(outcomes)
        self.dispatch_count = 0

    async def complete(self, request: ModelRequest) -> ModelResponse:
        del (
            request
        )  # The adapter is deterministic; request validation belongs to the caller.
        self.dispatch_count += 1
        if not self._outcomes:
            raise RuntimeError("Mock adapter has no queued outcome")
        outcome = self._outcomes.popleft()
        if isinstance(outcome, ProviderFailure):
            raise outcome
        return outcome
