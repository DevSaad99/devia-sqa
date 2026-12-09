"""User-controlled feature comparison contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


FeatureStatus = Literal["present", "absent", "unknown", "not_checked"]


class ComparisonOption(StrictModel):
    source_id: str | None
    label: str
    url: str | None
    snapshot_id: str | None
    retrieved_at: datetime | None
    excerpt: str | None
    extraction_status: Literal["extracted", "unavailable", "failed"] | None
    freshness_status: Literal["fresh", "stale"] | None


class ComparisonEvidence(StrictModel):
    snapshot_id: str
    title: str | None
    url: str
    retrieved_at: datetime
    excerpt: str
    extraction_status: Literal["extracted", "unavailable", "failed"]
    freshness_status: Literal["fresh", "stale"]


class ComparisonCell(StrictModel):
    source_id: str | None
    subject_label: str
    status: FeatureStatus
    value: str | None
    basis: Literal["user_provided", "research", "unknown", "unchecked"]
    evidence: ComparisonEvidence | None


class ComparisonFeature(StrictModel):
    key: str
    cells: list[ComparisonCell]


class DifferentiationResponse(StrictModel):
    evaluation_id: str
    idea_label: str
    candidates: list[ComparisonOption]
    features: list[ComparisonFeature]


class ComparisonEntryInput(StrictModel):
    source_id: str | None
    status: FeatureStatus
    value: str | None = Field(default=None, max_length=1000)
    evidence_snapshot_id: str | None = None

    @model_validator(mode="after")
    def validate_basis_fields(self):
        if self.source_id is None:
            if self.evidence_snapshot_id is not None:
                raise ValueError("User idea cells cannot cite a competitor snapshot")
            if self.status in {"present", "absent"} and not (self.value or "").strip():
                raise ValueError(
                    "Present or absent idea cells require a user-provided value"
                )
        elif self.status in {"present", "absent"} and self.evidence_snapshot_id is None:
            raise ValueError(
                "Present or absent competitor cells require a source excerpt"
            )
        elif self.status in {"unknown", "not_checked"} and self.evidence_snapshot_id:
            raise ValueError("Unknown and unchecked cells cannot cite a source")
        return self


class ComparisonFeatureInput(StrictModel):
    key: str = Field(min_length=1, max_length=160)
    entries: list[ComparisonEntryInput] = Field(min_length=1, max_length=20)

    @field_validator("key")
    @classmethod
    def trim_key(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Feature name is required")
        return value

    @model_validator(mode="after")
    def validate_subjects(self):
        subjects = [entry.source_id for entry in self.entries]
        if len(subjects) != len(set(subjects)):
            raise ValueError("A comparison subject can appear only once per feature")
        if None not in subjects:
            raise ValueError("Each feature must include the idea itself")
        return self


class ComparisonUpdateRequest(StrictModel):
    features: list[ComparisonFeatureInput] = Field(max_length=30)

    @model_validator(mode="after")
    def validate_feature_matrix(self):
        keys = [feature.key.casefold() for feature in self.features]
        if len(set(keys)) != len(keys):
            raise ValueError("Feature names must be unique")
        source_sets = [
            tuple(sorted(entry.source_id or "" for entry in feature.entries))
            for feature in self.features
        ]
        if source_sets and any(
            source_set != source_sets[0] for source_set in source_sets
        ):
            raise ValueError("Every feature must include the same comparison subjects")
        return self
