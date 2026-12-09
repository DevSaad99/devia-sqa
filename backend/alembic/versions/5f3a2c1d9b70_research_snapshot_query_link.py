"""Add query-scoped provenance fields to research snapshots."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "5f3a2c1d9b70"
down_revision: str | None = "91bd7f2a6e30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "research_queries",
        sa.Column("metadata_json", sa.JSON(), server_default="{}", nullable=False),
    )
    with op.batch_alter_table("source_snapshots") as batch_op:
        batch_op.add_column(
            sa.Column("research_query_id", sa.String(length=36), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_source_snapshots_research_query_id_research_queries",
            "research_queries",
            ["research_query_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.add_column(sa.Column("original_url", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("title", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "provider",
                sa.String(length=80),
                server_default="tavily",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("published_at", sa.String(length=80), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "extraction_status",
                sa.String(length=32),
                server_default="unavailable",
                nullable=False,
            )
        )
        batch_op.create_index(
            "ix_source_snapshots_research_query_id", ["research_query_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("source_snapshots") as batch_op:
        batch_op.drop_index("ix_source_snapshots_research_query_id")
        batch_op.drop_column("extraction_status")
        batch_op.drop_column("published_at")
        batch_op.drop_column("provider")
        batch_op.drop_column("title")
        batch_op.drop_column("original_url")
        batch_op.drop_constraint(
            "fk_source_snapshots_research_query_id_research_queries", type_="foreignkey"
        )
        batch_op.drop_column("research_query_id")
    op.drop_column("research_queries", "metadata_json")
