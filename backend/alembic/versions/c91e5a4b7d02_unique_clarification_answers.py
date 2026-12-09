"""Ensure one saved answer exists per clarification question.

Revision ID: c91e5a4b7d02
Revises: 8d2f1a70c4b6
Create Date: 2026-12-05
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c91e5a4b7d02"
down_revision: str | Sequence[str] | None = "8d2f1a70c4b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("clarification_answers") as batch_op:
        batch_op.create_unique_constraint(
            "uq_clarification_answers_round_id", ["round_id", "question_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("clarification_answers") as batch_op:
        batch_op.drop_constraint("uq_clarification_answers_round_id", type_="unique")
