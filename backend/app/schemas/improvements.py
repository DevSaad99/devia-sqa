"""Improvement decisions and confirmed revision contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


ImprovementDecisionKind = Literal["accepted", "rejected", "edited"]


class GeneratedImprovement(StrictModel):
    finding_ids: list[str] = Field(min_length=1, max_length=10)
    title: str = Field(min_length=1, max_length=240)
    proposed_change: str = Field(min_length=1, max_length=2_000)
    expected_effect: str = Field(min_length=1, max_length=1_000)
    effort_estimate: str | None = Field(default=None, max_length=500)
    tradeoffs: list[str] = Field(default_factory=list, max_length=10)
    assumptions: list[str] = Field(default_factory=list, max_length=10)
    evidence_refs: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("title", "proposed_change", "expected_effect")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class ImprovementGeneration(StrictModel):
    improvements: list[GeneratedImprovement] = Field(max_length=20)
    limitations: list[str] = Field(default_factory=list, max_length=20)


class ImprovementDecisionInput(StrictModel):
    decision: ImprovementDecisionKind
    edited_text: str | None = Field(default=None, max_length=2_000)
    rationale: str | None = Field(default=None, max_length=2_000)
    expected_revision: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_edit(self):
        if self.decision == "edited" and not (self.edited_text or "").strip():
            raise ValueError("Edited suggestions need replacement text")
        if self.decision != "edited" and self.edited_text is not None:
            raise ValueError("Only edited decisions can include replacement text")
        return self


class ImprovementDecisionRecord(StrictModel):
    id: str
    decision: ImprovementDecisionKind
    edited_text: str | None
    rationale: str | None
    revision_number: int
    decided_at: datetime


class ImprovementRecord(StrictModel):
    id: str
    finding_id: str
    related_finding_ids: list[str]
    title: str
    proposed_change: str
    expected_effect: str
    effort_estimate: str | None
    tradeoffs: list[str]
    assumptions: list[str]
    evidence_refs: list[str]
    provenance: dict[str, object]
    decision: ImprovementDecisionRecord | None


class ImprovementBatchResponse(StrictModel):
    id: str
    evaluation_id: str
    status: Literal["completed", "waiting_for_provider", "failed"]
    limitation: str | None
    provider_id: str | None
    model_id: str | None
    improvements: list[ImprovementRecord]


class RevisionDraftRequest(StrictModel):
    base_version_id: str
    decision_ids: list[str] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def unique_decisions(self):
        if len(self.decision_ids) != len(set(self.decision_ids)):
            raise ValueError("Decision IDs must be unique")
        return self


class RevisionChange(StrictModel):
    improvement_id: str
    decision_id: str
    finding_ids: list[str]
    title: str
    proposed_change: str
    expected_effect: str
    effort_estimate: str | None
    tradeoffs: list[str]
    assumptions: list[str]
    evidence_refs: list[str]
    decision: Literal["accepted", "edited"]


class RevisionDraftRecord(StrictModel):
    id: str
    status: Literal["draft", "confirmed"]
    base_version_id: str
    base_version_number: int
    selected_decision_ids: list[str]
    changes: list[RevisionChange]
    before: dict[str, object]
    after: dict[str, object]
    revision_number: int
    confirmed_version_id: str | None


class RevisionDraftListRecord(StrictModel):
    draft: RevisionDraftRecord | None


class ConfirmedRevisionResponse(StrictModel):
    draft: RevisionDraftRecord
    confirmed_version_id: str
    version_number: int
    confirmed_at: datetime
