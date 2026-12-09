"""Version scoring and assumption validation contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


CriterionKey = Literal[
    "customer_clarity",
    "differentiation",
    "feasibility",
    "budget_fit",
    "evidence_strength",
]

RUBRIC_CRITERIA = (
    "customer_clarity",
    "differentiation",
    "feasibility",
    "budget_fit",
    "evidence_strength",
)
FORMULA_VERSION = "readiness-mean-v1"
FORMULA_DESCRIPTION = "Arithmetic mean of rated 1–5 criteria, rounded to two decimals. Not-enough-information criteria are excluded; if none are rated, the total is not available. This is an assessment, not a probability of success."


class CriterionAssessment(StrictModel):
    criterion: CriterionKey
    score: int | None = Field(default=None, ge=1, le=5)
    explanation: str = Field(min_length=1, max_length=1200)
    evidence_refs: list[str] = Field(default_factory=list, max_length=10)
    what_improves: str = Field(min_length=1, max_length=1000)


class ValidationAction(StrictModel):
    assumption: str = Field(min_length=1, max_length=1000)
    low_cost_test: str = Field(min_length=1, max_length=1200)
    expected_observation: str = Field(min_length=1, max_length=1000)
    next_decision: str = Field(min_length=1, max_length=1000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=10)


class VersionAssessment(StrictModel):
    criteria: list[CriterionAssessment] = Field(min_length=5, max_length=5)
    validation_actions: list[ValidationAction] = Field(max_length=5)
    limitations: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def exactly_same_criteria(self):
        keys = [item.criterion for item in self.criteria]
        if set(keys) != set(RUBRIC_CRITERIA) or len(set(keys)) != len(RUBRIC_CRITERIA):
            raise ValueError(
                "Every rubric assessment must include the same five criteria exactly once"
            )
        return self


class VersionAssessmentRecord(StrictModel):
    criterion: CriterionKey
    score: int | None
    explanation: str
    evidence_refs: list[str]
    what_improves: str


class ValidationActionRecord(StrictModel):
    id: str
    assumption: str
    low_cost_test: str
    expected_observation: str
    next_decision: str
    evidence_refs: list[str]
    status: str
    created_at: datetime


class VersionRubricRecord(StrictModel):
    version_id: str
    version_number: int
    version_kind: Literal["original", "confirmed"]
    criteria: list[VersionAssessmentRecord]
    total_score: float | None
    formula_version: str
    provider_id: str | None
    model_id: str | None
    validation_actions: list[ValidationActionRecord]
    limitations: list[str]


class RubricRunResponse(StrictModel):
    run_id: str
    evaluation_id: str
    status: Literal["completed", "partial", "waiting_for_provider", "failed"]
    formula_version: str
    formula_description: str
    limitation: str | None
    scores: list[VersionRubricRecord]
