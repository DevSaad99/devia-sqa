"""Typed research API contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResearchRequest(StrictModel):
    query: str = Field(min_length=3, max_length=500)
    finding_ids: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("query")
    @classmethod
    def query_must_contain_text(cls, value: str) -> str:
        if len(value.strip()) < 3:
            raise ValueError("Query must contain at least three non-space characters")
        return value.strip()


class ResearchSource(StrictModel):
    id: str
    title: str | None
    original_url: str
    canonical_url: str
    provider: str
    retrieved_at: datetime
    published_at: str | None
    extraction_status: Literal["extracted", "unavailable", "failed"]
    freshness_status: Literal["fresh", "stale"]
    excerpt: str
    content_sha256: str
    finding_ids: list[str]
    evidence_statuses: dict[str, Literal["candidate", "supporting", "contradicting"]]


class ResearchResponse(StrictModel):
    evaluation_id: str
    query_id: str
    status: Literal["completed", "empty", "unavailable", "partial"]
    message: str
    sources: list[ResearchSource]
    duplicate_count: int
    rejected_count: int
    contradictory_evidence_visible: bool
    budgets: dict[str, int]
