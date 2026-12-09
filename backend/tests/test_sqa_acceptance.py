"""Phase 18 local latency, secret-template, and safe-error acceptance checks."""

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path

from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from alembic import command
from app.db.database import create_domain_engine, get_session
from app.main import app


def _setup(tmp_path: Path):
    database_url = str(
        URL.create(
            "sqlite+aiosqlite",
            database=str((tmp_path / "sqa.db").resolve()).replace("\\", "/"),
        )
    )
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")
    engine = create_domain_engine(database_url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def override_session() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    return engine


def test_thirty_local_list_save_and_version_reads_meet_three_second_gate(
    tmp_path: Path,
):
    engine = _setup(tmp_path)

    async def run() -> None:
        samples: list[tuple[str, float]] = []
        idea_ids: list[tuple[str, str]] = []
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                for index in range(10):
                    started = time.perf_counter()
                    response = await client.post(
                        "/api/v1/ideas",
                        headers={"Idempotency-Key": f"phase18-create-{index}"},
                        json={
                            "title": f"Local latency idea {index}",
                            "description": "Measure local save and version reads.",
                        },
                    )
                    samples.append(("save", time.perf_counter() - started))
                    assert response.status_code == 201, response.text
                    versions = await client.get(
                        f"/api/v1/ideas/{response.json()['id']}/versions"
                    )
                    assert versions.status_code == 200
                    idea_ids.append((response.json()["id"], versions.json()[0]["id"]))

                for _ in range(10):
                    started = time.perf_counter()
                    response = await client.get("/api/v1/ideas")
                    samples.append(("list", time.perf_counter() - started))
                    assert response.status_code == 200
                    assert len(response.json()) == 10

                for _ in range(10):
                    _idea_id, version_id = idea_ids[_]
                    started = time.perf_counter()
                    response = await client.get(f"/api/v1/versions/{version_id}")
                    samples.append(("version_read", time.perf_counter() - started))
                    assert response.status_code == 200
                    assert response.json()["id"] == version_id
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

        under_limit = sum(duration <= 3.0 for _, duration in samples)
        maximum = max(duration for _, duration in samples)
        print(
            f"SQA latency samples: {under_limit}/30 <= 3.000s; "
            f"max={maximum:.4f}s; "
            + ", ".join(
                f"{kind}={sum(duration for name, duration in samples if name == kind) / sum(name == kind for name, _ in samples):.4f}s mean"
                for kind in ("save", "list", "version_read")
            )
        )
        assert len(samples) == 30
        assert under_limit >= 29

    asyncio.run(run())


def test_example_environment_has_only_blank_secret_placeholders():
    project_root = Path(__file__).parents[2]
    example = project_root / ".env.example"
    assert example.exists()
    lines = example.read_text(encoding="utf-8").splitlines()
    secret_names = {
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "TAVILY_API_KEY",
    }
    assignments = {
        line.split("=", 1)[0]: line.split("=", 1)[1]
        for line in lines
        if "=" in line and not line.lstrip().startswith("#")
    }
    assert all(assignments.get(name) == "" for name in secret_names)
    assert not any(name.startswith("NEXT_PUBLIC_") for name in assignments)
    ignored = (project_root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignored
    assert ".env.*" in ignored
    assert "!.env.example" in ignored


def test_generic_http_errors_do_not_echo_provider_or_secret_text(tmp_path: Path):
    engine = _setup(tmp_path)

    async def run() -> None:
        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get("/api/v1/ideas/not-a-real-id")
                assert response.status_code == 404
                assert "secret" not in response.text.casefold()
                assert "authorization" not in response.text.casefold()
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())
