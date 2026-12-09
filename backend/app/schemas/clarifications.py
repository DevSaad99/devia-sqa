"""Typed clarification question and answer contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ContextField = Literal[
    "customer",
    "region",
    "budget",
    "goal",
    "stage",
    "skills_resources",
    "constraints",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClarificationQuestion(StrictModel):
    question_id: str
    field_key: ContextField
    prompt: str
    why_it_matters: str


class ClarificationAnswerInput(StrictModel):
    question_id: str = Field(min_length=1, max_length=100)
    choice: Literal["answered", "skip", "not_sure"]
    answer: str | None = Field(default=None, max_length=4_000)
    amount: float | None = Field(default=None, ge=0)
    currency: str | None = Field(
        default=None, min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$"
    )

    @model_validator(mode="after")
    def validate_answer_shape(self):
        has_text = bool(self.answer and self.answer.strip())
        has_budget = self.amount is not None or self.currency is not None
        if self.choice == "answered":
            if has_text and has_budget:
                raise ValueError(
                    "Provide a text answer or a structured budget, not both."
                )
            if not has_text and not (
                self.amount is not None and self.currency is not None
            ):
                raise ValueError("Answered questions need a value.")
        elif self.answer is not None or has_budget:
            raise ValueError("Skipped and not-sure answers must not include a value.")
        return self


class ClarificationAnswersInput(StrictModel):
    answers: list[ClarificationAnswerInput] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def question_ids_are_unique(self):
        ids = [answer.question_id for answer in self.answers]
        if len(ids) != len(set(ids)):
            raise ValueError(
                "Each clarification question can be answered once per request."
            )
        return self


class ClarificationAnswerResponse(StrictModel):
    question_id: str
    choice: Literal["answered", "skip", "not_sure"]
    answer: str | None
    amount: float | None = None
    currency: str | None = None


class ClarificationRoundResponse(StrictModel):
    id: str
    idea_id: str
    status: Literal["open", "complete"]
    questions: list[ClarificationQuestion]
    answers: list[ClarificationAnswerResponse]


class MissingContextResponse(StrictModel):
    idea_id: str
    missing_fields: list[ContextField]
    not_sure_fields: list[ContextField]
