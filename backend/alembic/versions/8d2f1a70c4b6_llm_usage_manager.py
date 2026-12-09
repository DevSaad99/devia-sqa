"""LLM operation idempotency and durable dispatch accounting.

Revision ID: 8d2f1a70c4b6
Revises: ff374fc1c50a
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "8d2f1a70c4b6"
down_revision: str | Sequence[str] | None = "ff374fc1c50a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "llm_operations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_key", sa.String(length=160), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("result_snapshot", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_operations")),
        sa.UniqueConstraint(
            "session_key", "idempotency_key", name=op.f("uq_llm_operations_session_key")
        ),
    )
    op.create_table(
        "session_dispatch_counters",
        sa.Column("session_key", sa.String(length=160), nullable=False),
        sa.Column("dispatch_count", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "session_key", name=op.f("pk_session_dispatch_counters")
        ),
    )
    with op.batch_alter_table("llm_calls") as batch:
        batch.add_column(sa.Column("operation_id", sa.String(length=36), nullable=True))
        batch.add_column(sa.Column("attempt_number", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("error_kind", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("input_hash", sa.String(length=64), nullable=True))
        batch.add_column(
            sa.Column("prompt_version", sa.String(length=80), nullable=True)
        )
        batch.add_column(
            sa.Column("schema_version", sa.String(length=80), nullable=True)
        )
        batch.create_foreign_key(
            op.f("fk_llm_calls_operation_id_llm_operations"),
            "llm_operations",
            ["operation_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_unique_constraint(
            op.f("uq_llm_calls_operation_id"), ["operation_id", "attempt_number"]
        )


def downgrade() -> None:
    with op.batch_alter_table("llm_calls") as batch:
        batch.drop_constraint(op.f("uq_llm_calls_operation_id"), type_="unique")
        batch.drop_constraint(
            op.f("fk_llm_calls_operation_id_llm_operations"), type_="foreignkey"
        )
        batch.drop_column("schema_version")
        batch.drop_column("prompt_version")
        batch.drop_column("input_hash")
        batch.drop_column("error_kind")
        batch.drop_column("attempt_number")
        batch.drop_column("operation_id")
    op.drop_table("session_dispatch_counters")
    op.drop_table("llm_operations")
