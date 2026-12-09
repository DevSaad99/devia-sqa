"""Persist research operation idempotency on query records."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "d91f4a6b2c80"
down_revision: str | None = "c5e7a1d3f809"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("research_queries") as batch_op:
        batch_op.add_column(sa.Column("idempotency_key", sa.String(160), nullable=True))
        batch_op.add_column(
            sa.Column("input_fingerprint", sa.String(64), nullable=True)
        )
        batch_op.create_unique_constraint(
            "uq_research_queries_evaluation_idempotency_key",
            ["evaluation_id", "idempotency_key"],
        )


def downgrade() -> None:
    with op.batch_alter_table("research_queries") as batch_op:
        batch_op.drop_constraint(
            "uq_research_queries_evaluation_idempotency_key", type_="unique"
        )
        batch_op.drop_column("input_fingerprint")
        batch_op.drop_column("idempotency_key")
