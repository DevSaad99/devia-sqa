"""Structured analysis model output and API response contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.clarifications import ContextField

AnalysisFindingType = Literal["strength", "concern", "risk", "assumption"]
FindingImpact = Literal["low", "medium", "high", "unknown"]
FindingBasis = Literal["user_provided", "research", "ai_assessment", "assumption"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GeneratedFinding(StrictModel):
    title: str = Field(min_length=1, max_length=240)
    explanation: str = Field(min_length=1, max_length=4_000)
    why_it_matters: str = Field(min_length=1, max_length=2_000)
    finding_type: AnalysisFindingType
    impact: FindingImpact
    confidence: float | None = Field(default=None, ge=0, le=1)


class AnalysisGeneration(StrictModel):
    findings: list[GeneratedFinding] = Field(max_length=20)
    incomplete: bool
    limitations: list[str] = Field(default_factory=list, max_length=20)


class AnalysisFindingResponse(StrictModel):
    id: str
    finding_type: Literal[
        "strength", "concern", "risk", "assumption", "missing_information"
    ]
    title: str
    explanation: str
    why_it_matters: str
    confidence: float | None
    impact: FindingImpact
    basis: FindingBasis
    source_ids: list[str]
    status: str
    provenance: dict[str, object]


class AnalysisResponse(StrictModel):
    evaluation_id: str
    idea_id: str
    draft_revision: int
    status: Literal["completed", "incomplete", "waiting_for_provider", "failed"]
    assessment_incomplete: bool
    input_fingerprint: str
    findings: list[AnalysisFindingResponse]
    limitations: list[str]
    provider_id: str | None = None
    model_id: str | None = None


class ContextGap(StrictModel):
    field_key: ContextField
    certainty: Literal["unset", "not_sure"]
