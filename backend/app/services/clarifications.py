"""Deterministic intake checks and persisted clarification rounds."""

import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utc_now
from app.db.models.domain import (
    ClarificationAnswer,
    ClarificationRound,
    Idea,
)
from app.db.models.domain import (
    IdeaContext as IdeaContextRecord,
)
from app.schemas.clarifications import (
    ClarificationAnswerInput,
    ClarificationAnswerResponse,
    ClarificationQuestion,
    ClarificationRoundResponse,
    ContextField,
    MissingContextResponse,
)
from app.schemas.ideas import IdeaContext

_FIELD_QUESTIONS: tuple[tuple[ContextField, str, str], ...] = (
    ("customer", "Who would use this first?", "A first user group helps scope demand."),
    (
        "goal",
        "What outcome should this idea create?",
        "The intended outcome shapes what to test.",
    ),
    (
        "region",
        "Where would you start?",
        "Location affects access, costs, and constraints.",
    ),
    (
        "budget",
        "What budget or resources can you start with?",
        "Available resources shape a feasible first step.",
    ),
    (
        "constraints",
        "What could limit a first version?",
        "Known constraints keep the first test realistic.",
    ),
    (
        "stage",
        "What stage is the idea at today?",
        "The current stage changes the useful next step.",
    ),
    (
        "skills_resources",
        "What skills or resources can you contribute?",
        "Available capabilities affect how to begin.",
    ),
)


def _context_certainty(context: IdeaContext, field_key: ContextField) -> str:
    field = getattr(context, field_key)
    return field.certainty


def _question_rows(context: IdeaContext) -> list[ClarificationQuestion]:
    questions = [
        ClarificationQuestion(
            question_id=f"context_{field_key}",
            field_key=field_key,
            prompt=prompt,
            why_it_matters=why,
        )
        for field_key, prompt, why in _FIELD_QUESTIONS
        if _context_certainty(context, field_key) == "unset"
    ]
    return questions[:5]


def _response(
    clarification: ClarificationRound,
    answers: list[ClarificationAnswer],
) -> ClarificationRoundResponse:
    question_fields = {
        question["question_id"]: question["field_key"]
        for question in clarification.questions
    }
    answer_responses = []
    for answer in answers:
        amount = None
        currency = None
        if question_fields.get(answer.question_id) == "budget" and answer.answer:
            value = json.loads(answer.answer)
            amount = float(value["amount"])
            currency = str(value["currency"])
        answer_responses.append(
            ClarificationAnswerResponse(
                question_id=answer.question_id,
                choice={"known": "answered", "skipped": "skip", "not_sure": "not_sure"}[
                    answer.certainty_status
                ],
                answer=None if amount is not None else answer.answer,
                amount=amount,
                currency=currency,
            )
        )
    return ClarificationRoundResponse(
        id=clarification.id,
        idea_id=clarification.idea_id,
        status=clarification.status,
        questions=[
            ClarificationQuestion.model_validate(q) for q in clarification.questions
        ],
        answers=answer_responses,
    )


async def missing_context(
    session: AsyncSession, idea_id: str
) -> MissingContextResponse:
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    context_record = await session.get(IdeaContextRecord, idea_id)
    context = IdeaContext.model_validate(
        context_record.fields_json if context_record else {}
    )
    fields: list[ContextField] = [item[0] for item in _FIELD_QUESTIONS]
    return MissingContextResponse(
        idea_id=idea_id,
        missing_fields=[
            key for key in fields if _context_certainty(context, key) == "unset"
        ],
        not_sure_fields=[
            key for key in fields if _context_certainty(context, key) == "not_sure"
        ],
    )


async def create_or_get_round(
    session: AsyncSession, idea_id: str
) -> ClarificationRoundResponse:
    idea = await session.get(Idea, idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    existing = await session.scalar(
        select(ClarificationRound)
        .where(
            ClarificationRound.idea_id == idea_id, ClarificationRound.status == "open"
        )
        .order_by(ClarificationRound.created_at.desc())
    )
    if existing is not None:
        answers = list(
            (
                await session.scalars(
                    select(ClarificationAnswer)
                    .where(ClarificationAnswer.round_id == existing.id)
                    .order_by(ClarificationAnswer.question_id)
                )
            ).all()
        )
        return _response(existing, answers)

    context_record = await session.get(IdeaContextRecord, idea_id)
    context = IdeaContext.model_validate(
        context_record.fields_json if context_record else {}
    )
    questions = _question_rows(context)
    clarification = ClarificationRound(
        idea_id=idea_id,
        status="open" if questions else "complete",
        questions=[question.model_dump(mode="json") for question in questions],
    )
    session.add(clarification)
    await session.commit()
    await session.refresh(clarification)
    return _response(clarification, [])


async def get_round(session: AsyncSession, round_id: str) -> ClarificationRoundResponse:
    clarification = await session.get(ClarificationRound, round_id)
    if clarification is None:
        raise HTTPException(status_code=404, detail="Clarification round not found")
    answers = list(
        (
            await session.scalars(
                select(ClarificationAnswer)
                .where(ClarificationAnswer.round_id == round_id)
                .order_by(ClarificationAnswer.question_id)
            )
        ).all()
    )
    return _response(clarification, answers)


async def save_answers(
    session: AsyncSession,
    round_id: str,
    submitted: list[ClarificationAnswerInput],
) -> ClarificationRoundResponse:
    clarification = await session.get(ClarificationRound, round_id)
    if clarification is None:
        raise HTTPException(status_code=404, detail="Clarification round not found")
    questions = {
        question["question_id"]: ClarificationQuestion.model_validate(question)
        for question in clarification.questions
    }
    if {item.question_id for item in submitted} != set(questions):
        raise HTTPException(
            status_code=422, detail="Answer every question in this round"
        )

    existing_rows = list(
        (
            await session.scalars(
                select(ClarificationAnswer).where(
                    ClarificationAnswer.round_id == round_id
                )
            )
        ).all()
    )
    existing_by_question = {row.question_id: row for row in existing_rows}
    if clarification.status == "complete":
        submitted_shape = {
            item.question_id: _stored_answer(
                item, questions[item.question_id].field_key
            )
            for item in submitted
        }
        existing_shape = {
            row.question_id: (row.answer, row.certainty_status) for row in existing_rows
        }
        if submitted_shape != existing_shape:
            raise HTTPException(
                status_code=409, detail="Clarification round is already complete"
            )
        return _response(clarification, existing_rows)

    idea = await session.get(Idea, clarification.idea_id)
    if idea is None:
        raise HTTPException(status_code=404, detail="Idea not found")
    context_record = await session.get(IdeaContextRecord, clarification.idea_id)
    context = IdeaContext.model_validate(
        context_record.fields_json if context_record else {}
    )
    context_values = context.model_dump(mode="json")

    for item in submitted:
        question = questions[item.question_id]
        stored_answer, certainty_status = _stored_answer(item, question.field_key)
        if item.choice == "answered":
            if question.field_key == "budget":
                if (
                    item.amount is None
                    or item.currency is None
                    or item.answer is not None
                ):
                    raise HTTPException(
                        status_code=422,
                        detail="Budget answers need amount and currency",
                    )
                context_values["budget"] = {
                    "amount": item.amount,
                    "currency": item.currency.upper(),
                    "certainty": "known",
                }
            else:
                if (
                    not item.answer
                    or not item.answer.strip()
                    or item.amount is not None
                ):
                    raise HTTPException(
                        status_code=422, detail="This question needs a text answer"
                    )
                context_values[question.field_key] = {
                    "value": item.answer.strip(),
                    "certainty": "known",
                }
        elif item.choice == "not_sure":
            context_values[question.field_key] = (
                {"amount": None, "currency": None, "certainty": "not_sure"}
                if question.field_key == "budget"
                else {"value": None, "certainty": "not_sure"}
            )

        row = existing_by_question.get(item.question_id)
        if row is None:
            row = ClarificationAnswer(
                round_id=round_id,
                question_id=item.question_id,
                answer=stored_answer,
                certainty_status=certainty_status,
            )
            session.add(row)
        else:
            row.answer = stored_answer
            row.certainty_status = certainty_status

    context = IdeaContext.model_validate(context_values)
    if context_record is None:
        context_record = IdeaContextRecord(
            idea_id=clarification.idea_id,
            fields_json=context.model_dump(mode="json"),
            certainty_status="provided",
        )
        session.add(context_record)
    else:
        context_record.fields_json = context.model_dump(mode="json")
    context_record.certainty_status = (
        "contains_not_sure"
        if any(
            _context_certainty(context, field_key) == "not_sure"
            for field_key, _, _ in _FIELD_QUESTIONS
        )
        else "provided"
    )
    idea.updated_at = utc_now()
    clarification.status = "complete"
    await session.commit()
    await session.refresh(clarification)
    saved_rows = list(
        (
            await session.scalars(
                select(ClarificationAnswer)
                .where(ClarificationAnswer.round_id == round_id)
                .order_by(ClarificationAnswer.question_id)
            )
        ).all()
    )
    return _response(clarification, saved_rows)


def _stored_answer(
    item: ClarificationAnswerInput, field_key: ContextField
) -> tuple[str | None, str]:
    if item.choice == "skip":
        return None, "skipped"
    if item.choice == "not_sure":
        return None, "not_sure"
    if field_key == "budget":
        if item.amount is None or item.currency is None:
            return None, "known"
        return json.dumps(
            {"amount": item.amount, "currency": item.currency.upper()},
            sort_keys=True,
            separators=(",", ":"),
        ), "known"
    return item.answer.strip() if item.answer else None, "known"
