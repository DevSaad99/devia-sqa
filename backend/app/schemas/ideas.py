"""Typed idea and immutable version API contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Certainty = Literal["known", "not_sure", "unset"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextContextField(StrictModel):
    value: str | None = None
    certainty: Certainty = "unset"

    @model_validator(mode="after")
    def value_matches_certainty(self):
        if self.certainty == "known" and (self.value is None or not self.value.strip()):
            raise ValueError("Known context needs a non-empty value.")
        if self.certainty != "known" and self.value is not None:
            raise ValueError("Unset and not-sure context must not contain a value.")
        return self


class BudgetContextField(StrictModel):
    amount: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    certainty: Certainty = "unset"

    @model_validator(mode="after")
    def value_matches_certainty(self):
        has_value = self.amount is not None or self.currency is not None
        if self.certainty == "known" and (self.amount is None or self.currency is None):
            raise ValueError("Known budget needs an amount and currency.")
        if self.certainty != "known" and has_value:
            raise ValueError("Unset and not-sure budget must not contain a value.")
        return self


class IdeaContext(StrictModel):
    customer: TextContextField = Field(default_factory=TextContextField)
    region: TextContextField = Field(default_factory=TextContextField)
    budget: BudgetContextField = Field(default_factory=BudgetContextField)
    goal: TextContextField = Field(default_factory=TextContextField)
    stage: TextContextField = Field(default_factory=TextContextField)
    skills_resources: TextContextField = Field(default_factory=TextContextField)
    constraints: TextContextField = Field(default_factory=TextContextField)


class IdeaCreate(StrictModel):
    title: str = Field(min_length=1, max_length=240)
    description: str = Field(min_length=1, max_length=20_000)
    idea_type: str | None = Field(default=None, max_length=80)
    context: IdeaContext = Field(default_factory=IdeaContext)

    @model_validator(mode="after")
    def trim_required_text(self):
        if not self.title.strip() or not self.description.strip():
            raise ValueError("Title and description must not be blank.")
        return self


class IdeaPatch(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = Field(default=None, min_length=1, max_length=20_000)
    idea_type: str | None = Field(default=None, max_length=80)
    context: IdeaContext | None = None

    @model_validator(mode="after")
    def trim_required_text(self):
        if self.title is not None and not self.title.strip():
            raise ValueError("Title must not be blank.")
        if self.description is not None and not self.description.strip():
            raise ValueError("Description must not be blank.")
        return self


class IdeaResponse(StrictModel):
    id: str
    title: str
    description: str
    idea_type: str | None
    status: str
    draft_revision: int
    context: IdeaContext
    created_at: datetime
    updated_at: datetime


class IdeaVersionResponse(StrictModel):
    id: str
    idea_id: str
    version_number: int
    parent_version_id: str | None
    kind: Literal["original", "confirmed"]
    snapshot: dict[str, object]
    confirmed_at: datetime | None
    created_at: datetime
