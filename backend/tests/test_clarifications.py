import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.db.database import create_domain_engine, get_session
from app.db.models.domain import Idea
from app.db.models.domain import IdeaContext as IdeaContextRecord
from app.main import app


def test_clarification_round_is_bounded_and_saves_distinct_choices(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "clarifications.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = str(
        URL.create(
            "sqlite+aiosqlite", database=str(database_path.resolve()).replace("\\", "/")
        )
    )
    command.upgrade(config, "head")
    engine = create_domain_engine(
        str(
            URL.create(
                "sqlite+aiosqlite",
                database=str(database_path.resolve()).replace("\\", "/"),
            )
        )
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = override_session

    async def exercise_api() -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            created = await client.post(
                "/api/v1/ideas",
                headers={"Idempotency-Key": "phase10-create"},
                json={
                    "title": "Community tool library",
                    "description": "Lend tools to nearby residents.",
                },
            )
            assert created.status_code == 201
            idea = created.json()
            idea_id = idea["id"]

            status = await client.get(f"/api/v1/ideas/{idea_id}/context-status")
            assert status.status_code == 200
            assert len(status.json()["missing_fields"]) == 7
            assert status.json()["not_sure_fields"] == []

            opened = await client.post(f"/api/v1/ideas/{idea_id}/clarifications")
            assert opened.status_code == 201
            round_data = opened.json()
            assert round_data["status"] == "open"
            assert len(round_data["questions"]) == 5
            assert (
                len({question["question_id"] for question in round_data["questions"]})
                == 5
            )
            replay = await client.post(f"/api/v1/ideas/{idea_id}/clarifications")
            assert replay.json() == round_data

            choices = {
                "customer": {"choice": "answered", "answer": "Nearby residents"},
                "goal": {"choice": "not_sure"},
                "region": {"choice": "skip"},
                "budget": {
                    "choice": "answered",
                    "amount": 8000,
                    "currency": "pkr",
                },
                "constraints": {"choice": "skip"},
            }
            answers = [
                {
                    "question_id": question["question_id"],
                    **choices[question["field_key"]],
                }
                for question in round_data["questions"]
            ]
            saved = await client.put(
                f"/api/v1/clarifications/{round_data['id']}/answers",
                json={"answers": answers},
            )
            assert saved.status_code == 200, saved.text
            saved_data = saved.json()
            assert saved_data["status"] == "complete"
            assert len(saved_data["answers"]) == 5
            assert {answer["choice"] for answer in saved_data["answers"]} == {
                "answered",
                "skip",
                "not_sure",
            }
            budget_answer = next(
                answer
                for answer in saved_data["answers"]
                if answer["question_id"] == "context_budget"
            )
            assert budget_answer["amount"] == 8000
            assert budget_answer["currency"] == "PKR"
            answer_replay = await client.put(
                f"/api/v1/clarifications/{round_data['id']}/answers",
                json={"answers": answers},
            )
            assert answer_replay.status_code == 200
            assert answer_replay.json() == saved_data

            current = await client.get(f"/api/v1/ideas/{idea_id}")
            assert current.json()["context"]["customer"] == {
                "value": "Nearby residents",
                "certainty": "known",
            }
            assert current.json()["context"]["goal"] == {
                "value": None,
                "certainty": "not_sure",
            }
            assert current.json()["context"]["region"]["certainty"] == "unset"
            assert current.json()["context"]["budget"] == {
                "amount": 8000.0,
                "currency": "PKR",
                "certainty": "known",
            }
            status_after = await client.get(f"/api/v1/ideas/{idea_id}/context-status")
            assert "goal" in status_after.json()["not_sure_fields"]
            assert "region" in status_after.json()["missing_fields"]

            changed = [dict(answer) for answer in answers]
            changed[0]["answer"] = "A made-up different answer"
            conflict = await client.put(
                f"/api/v1/clarifications/{round_data['id']}/answers",
                json={"answers": changed},
            )
            assert conflict.status_code == 409
            assert "A made-up different answer" not in conflict.text

            async with sessions() as session:
                context = await session.get(IdeaContextRecord, idea_id)
                saved_idea = await session.get(Idea, idea_id)
                assert context is not None and saved_idea is not None
                assert context.fields_json["customer"]["value"] == "Nearby residents"
                assert saved_idea.draft_revision == 2

    try:
        asyncio.run(exercise_api())
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())


def test_known_and_not_sure_fields_are_excluded_from_generated_questions(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "complete-context.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = str(
        URL.create(
            "sqlite+aiosqlite", database=str(database_path.resolve()).replace("\\", "/")
        )
    )
    command.upgrade(config, "head")
    engine = create_domain_engine(
        str(
            URL.create(
                "sqlite+aiosqlite",
                database=str(database_path.resolve()).replace("\\", "/"),
            )
        )
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = override_session

    async def exercise_api() -> None:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            created = await client.post(
                "/api/v1/ideas",
                headers={"Idempotency-Key": "phase10-known"},
                json={
                    "title": "Known context",
                    "description": "Some context is already recorded.",
                    "context": {
                        "customer": {"value": "Gardeners", "certainty": "known"},
                        "region": {"certainty": "not_sure"},
                    },
                },
            )
            idea_id = created.json()["id"]
            opened = await client.post(f"/api/v1/ideas/{idea_id}/clarifications")
            assert opened.status_code == 201
            assert len(opened.json()["questions"]) == 5
            asked_fields = {item["field_key"] for item in opened.json()["questions"]}
            assert "customer" not in asked_fields
            assert "region" not in asked_fields
            status = await client.get(f"/api/v1/ideas/{idea_id}/context-status")
            assert "customer" not in status.json()["missing_fields"]
            assert "region" not in status.json()["missing_fields"]
            assert "region" in status.json()["not_sure_fields"]

    try:
        asyncio.run(exercise_api())
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())
