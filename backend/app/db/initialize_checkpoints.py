"""Initialize the separate LangGraph checkpoint database from the CLI."""

import asyncio

from app.db.checkpoint import initialize_checkpoint_store


def main() -> None:
    asyncio.run(initialize_checkpoint_store())
    print("LangGraph checkpoint store initialized.")


if __name__ == "__main__":
    main()
