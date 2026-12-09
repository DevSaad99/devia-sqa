"""Add optimistic finding updates and revision provenance."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "74b2d9c0a1ef"
down_revision: str | None = "5f3a2c1d9b70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "findings",
        sa.Column("revision_number", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "finding_revisions",
        sa.Column("provenance", sa.JSON(), server_default="{}", nullable=False),
    )
    with op.batch_alter_table("debate_messages") as batch_op:
        batch_op.add_column(sa.Column("idempotency_key", sa.String(length=160)))
        batch_op.add_column(sa.Column("request_fingerprint", sa.String(length=64)))
        batch_op.create_unique_constraint(
            "uq_debate_messages_thread_id_idempotency_key",
            ["thread_id", "idempotency_key"],
        )


def downgrade() -> None:
    with op.batch_alter_table("debate_messages") as batch_op:
        batch_op.drop_constraint(
            "uq_debate_messages_thread_id_idempotency_key", type_="unique"
        )
        batch_op.drop_column("request_fingerprint")
        batch_op.drop_column("idempotency_key")
    op.drop_column("finding_revisions", "provenance")
    op.drop_column("findings", "revision_number")
