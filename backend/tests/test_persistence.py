import asyncio
import sqlite3
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from alembic import command
from app.db.checkpoint import initialize_checkpoint_store
from app.db.database import create_domain_engine, verify_foreign_keys


def upgrade_database(database_path: Path) -> None:
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = str(
        URL.create(
            "sqlite+aiosqlite",
            database=str(database_path.resolve()).replace("\\", "/"),
        )
    )
    command.upgrade(config, "head")


def sqlite_tables(database_path: Path) -> set[str]:
    with sqlite3.connect(database_path) as connection:
        return {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }


def test_empty_domain_database_migrates_reopens_and_is_separate_from_graph_state(
    tmp_path: Path,
) -> None:
    domain_path = tmp_path / "domain.db"
    checkpoint_path = tmp_path / "checkpoints.db"
    upgrade_database(domain_path)

    expected_domain_tables = {
        "ideas",
        "idea_versions",
        "idea_context",
        "evaluation_sessions",
        "findings",
        "sources",
        "artifacts",
        "llm_calls",
        "tool_calls",
        "alembic_version",
    }
    first_open_tables = sqlite_tables(domain_path)
    assert expected_domain_tables.issubset(first_open_tables)
    upgrade_database(domain_path)
    assert sqlite_tables(domain_path) == first_open_tables

    async def check_database_constraints() -> None:
        engine = create_domain_engine(
            str(
                URL.create(
                    "sqlite+aiosqlite",
                    database=str(domain_path.resolve()).replace("\\", "/"),
                )
            )
        )
        try:
            async with engine.connect() as connection:
                async with AsyncSession(bind=connection) as session:
                    assert await verify_foreign_keys(session)
                await connection.commit()
                with pytest.raises(IntegrityError):
                    async with connection.begin():
                        await connection.execute(
                            text(
                                "INSERT INTO evaluation_events "
                                "(id, evaluation_id, sequence_number, event_type, summary, created_at) "
                                "VALUES ('orphan', 'missing-evaluation', 1, 'test', '{}', CURRENT_TIMESTAMP)"
                            )
                        )
        finally:
            await engine.dispose()

    asyncio.run(check_database_constraints())
    asyncio.run(initialize_checkpoint_store(checkpoint_path))

    checkpoint_tables = sqlite_tables(checkpoint_path)
    assert checkpoint_tables
    assert "ideas" not in checkpoint_tables
    assert "checkpoints" in checkpoint_tables
    assert "checkpoints" not in first_open_tables


def test_phase4_migration_keeps_existing_draft_rows(tmp_path: Path) -> None:
    database_path = tmp_path / "existing-domain.db"
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = str(
        URL.create(
            "sqlite+aiosqlite",
            database=str(database_path.resolve()).replace("\\", "/"),
        )
    )
    command.upgrade(config, "a1a80c0caa73")

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO ideas "
            "(id, title, idea_type, current_draft, status, created_at, updated_at) "
            "VALUES ('existing-idea', 'Existing draft', NULL, '{\"description\":\"kept\"}', "
            "'draft', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )

    command.upgrade(config, "head")

    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            "SELECT title, draft_revision FROM ideas WHERE id = 'existing-idea'"
        ).fetchone()
        assert row == ("Existing draft", 1)
