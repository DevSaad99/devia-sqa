"""Tie analysis evaluations to a draft revision and idempotency key.

Revision ID: 91bd7f2a6e30
Revises: c91e5a4b7d02
Create Date: 2026-12-06
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "91bd7f2a6e30"
down_revision: str | Sequence[str] | None = "c91e5a4b7d02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("evaluation_sessions") as batch_op:
        batch_op.add_column(sa.Column("draft_revision", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("idempotency_key", sa.String(length=160), nullable=True)
        )
        batch_op.add_column(
            sa.Column("input_fingerprint", sa.String(length=64), nullable=True)
        )
        batch_op.create_unique_constraint(
            "uq_evaluation_sessions_idea_id",
            ["idea_id", "draft_revision", "idempotency_key"],
        )


def downgrade() -> None:
    with op.batch_alter_table("evaluation_sessions") as batch_op:
        batch_op.drop_constraint("uq_evaluation_sessions_idea_id", type_="unique")
        batch_op.drop_column("input_fingerprint")
        batch_op.drop_column("idempotency_key")
        batch_op.drop_column("draft_revision")
