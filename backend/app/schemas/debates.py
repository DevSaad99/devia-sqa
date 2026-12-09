"""Finding-scoped discussion and status-history contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


FindingStatus = Literal["open", "discussed", "addressed", "dismissed", "unresolved"]
DebateIntent = Literal["why", "context"]


class DebateMessageInput(StrictModel):
    content: str = Field(min_length=1, max_length=4_000)
    intent: DebateIntent = "context"
    evidence_refs: list[str] = Field(default_factory=list, max_length=10)
    proposed_status: FindingStatus | None = None
    rationale: str | None = Field(default=None, max_length=2_000)
    expected_revision: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_status_update(self):
        if self.proposed_status is not None:
            if self.expected_revision is None:
                raise ValueError("Status updates require the finding revision")
            if not self.rationale or len(self.rationale.strip()) < 20:
                raise ValueError(
                    "Status updates require a rationale of at least 20 characters"
                )
            if not self.evidence_refs:
                raise ValueError(
                    "Status updates require linked supporting or contradicting evidence"
                )
        return self


class DebateEvidence(StrictModel):
    snapshot_id: str
    title: str | None
    url: str
    retrieved_at: datetime
    excerpt: str
    support_status: Literal["candidate", "supporting", "contradicting"]


class DebateMessage(StrictModel):
    id: str
    speaker: Literal["user", "assistant"]
    content: str
    evidence_refs: list[str]
    created_at: datetime


class FindingRevisionRecord(StrictModel):
    id: str
    previous_status: str | None
    new_status: FindingStatus
    rationale: str | None
    source_refs: list[str]
    provenance: dict[str, object]
    created_at: datetime


class DebateFinding(StrictModel):
    id: str
    finding_type: str
    title: str
    explanation: str
    why_it_matters: str
    status: FindingStatus
    revision_number: int
    provenance: dict[str, object]


class FindingDebateResponse(StrictModel):
    finding: DebateFinding
    thread_id: str | None
    messages: list[DebateMessage]
    history: list[FindingRevisionRecord]
    available_evidence: list[DebateEvidence]
