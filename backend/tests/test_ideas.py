import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.db.database import create_domain_engine, get_session
from app.db.models.domain import IdeaVersion
from app.main import app


def test_idea_drafts_idempotency_context_and_immutable_versions(tmp_path: Path) -> None:
    database_path = tmp_path / "ideas.db"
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
            payload = {
                "title": "Campus Cart",
                "description": "Deliver essentials to dorms.",
                "idea_type": "service",
                "context": {
                    "customer": {"certainty": "not_sure"},
                    "region": {"value": "Lahore", "certainty": "known"},
                },
            }
            created = await client.post(
                "/api/v1/ideas",
                json=payload,
                headers={"Idempotency-Key": "create-idea-1"},
            )
            assert created.status_code == 201
            first = created.json()
            assert first["draft_revision"] == 1
            assert first["context"]["customer"] == {
                "value": None,
                "certainty": "not_sure",
            }
            assert created.headers["etag"] == '"draft-1"'

            replay = await client.post(
                "/api/v1/ideas",
                json=payload,
                headers={"Idempotency-Key": "create-idea-1"},
            )
            assert replay.status_code == 201
            assert replay.json()["id"] == first["id"]
            mismatch = await client.post(
                "/api/v1/ideas",
                json={**payload, "title": "Different title"},
                headers={"Idempotency-Key": "create-idea-1"},
            )
            assert mismatch.status_code == 409
            assert mismatch.json()["error"]["code"] == "conflict"

            invalid_context = await client.post(
                "/api/v1/ideas",
                json={
                    **payload,
                    "context": {
                        "customer": {
                            "value": "someone",
                            "certainty": "not_sure",
                        }
                    },
                },
                headers={"Idempotency-Key": "invalid-context"},
            )
            assert invalid_context.status_code == 422
            assert "someone" not in invalid_context.text

            listed = await client.get("/api/v1/ideas")
            assert [item["id"] for item in listed.json()] == [first["id"]]
            reopened = await client.get(f"/api/v1/ideas/{first['id']}")
            assert reopened.json()["description"] == "Deliver essentials to dorms."

            patch_body = {
                "title": "Campus Cart pilot",
                "description": "A smaller pilot.",
            }
            patch_headers = {
                "If-Match": '"draft-1"',
                "Idempotency-Key": "edit-idea-1",
            }
            updated = await client.patch(
                f"/api/v1/ideas/{first['id']}", json=patch_body, headers=patch_headers
            )
            assert updated.status_code == 200
            assert updated.json()["draft_revision"] == 2
            assert updated.headers["etag"] == '"draft-2"'

            patch_replay = await client.patch(
                f"/api/v1/ideas/{first['id']}", json=patch_body, headers=patch_headers
            )
            assert patch_replay.status_code == 200
            assert patch_replay.json() == updated.json()

            stale = await client.patch(
                f"/api/v1/ideas/{first['id']}",
                json={"title": "Stale edit"},
                headers={"If-Match": '"draft-1"', "Idempotency-Key": "stale-edit"},
            )
            assert stale.status_code == 409
            assert stale.json()["error"]["code"] == "conflict"

            versions = await client.get(f"/api/v1/ideas/{first['id']}/versions")
            assert versions.status_code == 200
            assert len(versions.json()) == 1
            original = versions.json()[0]
            assert original["kind"] == "original"
            assert original["snapshot"]["title"] == "Campus Cart"
            assert original["snapshot"]["description"] == "Deliver essentials to dorms."
            version = await client.get(f"/api/v1/versions/{original['id']}")
            assert version.json() == original

        async with sessions() as session:
            confirmed = IdeaVersion(
                idea_id=first["id"],
                version_number=2,
                parent_version_id=original["id"],
                kind="confirmed",
                snapshot={"title": "Confirmed pilot"},
            )
            session.add(confirmed)
            await session.flush()
            confirmed_id = confirmed.id
            await session.commit()
            with pytest.raises(IntegrityError):
                await session.execute(
                    update(IdeaVersion)
                    .where(IdeaVersion.id == original["id"])
                    .values(snapshot={"title": "overwritten"})
                )
            await session.rollback()

            with pytest.raises(IntegrityError):
                await session.execute(
                    delete(IdeaVersion).where(IdeaVersion.id == confirmed_id)
                )
            await session.rollback()

    try:
        asyncio.run(exercise_api())
    finally:
        app.dependency_overrides.clear()
        asyncio.run(engine.dispose())
