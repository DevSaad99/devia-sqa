"""Separate lifecycle helper for the supported LangGraph SQLite checkpointer."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from app.core.settings import settings


def checkpoint_path(path: Path | str | None = None) -> Path:
    resolved = Path(path or settings.langgraph_checkpoint_db).expanduser().resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


@asynccontextmanager
async def open_checkpoint_saver(
    path: Path | str | None = None,
) -> AsyncIterator[object]:
    # LangGraph's SQLite checkpoint package recommends strict MessagePack decoding.
    if not settings.langgraph_strict_msgpack:
        raise RuntimeError("Strict LangGraph checkpoint decoding must remain enabled.")
    os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    async with AsyncSqliteSaver.from_conn_string(str(checkpoint_path(path))) as saver:
        await saver.setup()
        yield saver


async def initialize_checkpoint_store(path: Path | str | None = None) -> None:
    async with open_checkpoint_saver(path):
        pass
