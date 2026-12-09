"""Persist suggestion batches, explicit decisions, and revision drafts."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b3d4e8f1a602"
down_revision: str | None = "74b2d9c0a1ef"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "improvement_batches",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("evaluation_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider_id", sa.String(length=128), nullable=True),
        sa.Column("model_id", sa.String(length=256), nullable=True),
        sa.Column("limitation", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["evaluation_id"],
            ["evaluation_sessions.id"],
            name=op.f("fk_improvement_batches_evaluation_id_evaluation_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_improvement_batches")),
        sa.UniqueConstraint(
            "evaluation_id", "idempotency_key", name="uq_improvement_batches_eval_key"
        ),
    )
    with op.batch_alter_table("improvements") as batch_op:
        batch_op.add_column(sa.Column("batch_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column(
                "title",
                sa.String(length=240),
                server_default="Suggested change",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column("expected_effect", sa.Text(), server_default="", nullable=False)
        )
        batch_op.add_column(sa.Column("effort_estimate", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("assumptions", sa.JSON(), server_default="[]", nullable=False)
        )
        batch_op.add_column(
            sa.Column("evidence_refs", sa.JSON(), server_default="[]", nullable=False)
        )
        batch_op.add_column(
            sa.Column(
                "related_finding_ids", sa.JSON(), server_default="[]", nullable=False
            )
        )
        batch_op.add_column(
            sa.Column("provenance", sa.JSON(), server_default="{}", nullable=False)
        )
        batch_op.create_foreign_key(
            "fk_improvements_batch_id_improvement_batches",
            "improvement_batches",
            ["batch_id"],
            ["id"],
            ondelete="CASCADE",
        )
    with op.batch_alter_table("improvement_decisions") as batch_op:
        batch_op.add_column(
            sa.Column(
                "revision_number", sa.Integer(), server_default="1", nullable=False
            )
        )
        batch_op.create_unique_constraint(
            "uq_improvement_decisions_improvement_id", ["improvement_id"]
        )
    with op.batch_alter_table("revision_drafts") as batch_op:
        batch_op.add_column(
            sa.Column("idempotency_key", sa.String(length=160), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "request_fingerprint",
                sa.String(length=64),
                server_default="",
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "revision_number", sa.Integer(), server_default="1", nullable=False
            )
        )
        batch_op.add_column(
            sa.Column("confirmed_version_id", sa.String(length=36), nullable=True)
        )
        batch_op.add_column(
            sa.Column("confirmation_key", sa.String(length=160), nullable=True)
        )
    op.execute(
        sa.text(
            "UPDATE revision_drafts SET idempotency_key = 'legacy-' || id WHERE idempotency_key IS NULL"
        )
    )
    with op.batch_alter_table("revision_drafts") as batch_op:
        batch_op.alter_column(
            "idempotency_key", existing_type=sa.String(length=160), nullable=False
        )
        batch_op.create_unique_constraint(
            "uq_revision_drafts_idea_id_idempotency_key", ["idea_id", "idempotency_key"]
        )
        batch_op.create_foreign_key(
            "fk_revision_drafts_confirmed_version_id_idea_versions",
            "idea_versions",
            ["confirmed_version_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("revision_drafts") as batch_op:
        batch_op.drop_constraint(
            "fk_revision_drafts_confirmed_version_id_idea_versions", type_="foreignkey"
        )
        batch_op.drop_constraint(
            "uq_revision_drafts_idea_id_idempotency_key", type_="unique"
        )
        batch_op.drop_column("confirmation_key")
        batch_op.drop_column("confirmed_version_id")
        batch_op.drop_column("revision_number")
        batch_op.drop_column("request_fingerprint")
        batch_op.drop_column("idempotency_key")
    with op.batch_alter_table("improvement_decisions") as batch_op:
        batch_op.drop_constraint(
            "uq_improvement_decisions_improvement_id", type_="unique"
        )
        batch_op.drop_column("revision_number")
    with op.batch_alter_table("improvements") as batch_op:
        batch_op.drop_constraint(
            "fk_improvements_batch_id_improvement_batches", type_="foreignkey"
        )
        batch_op.drop_column("provenance")
        batch_op.drop_column("related_finding_ids")
        batch_op.drop_column("evidence_refs")
        batch_op.drop_column("assumptions")
        batch_op.drop_column("effort_estimate")
        batch_op.drop_column("expected_effect")
        batch_op.drop_column("title")
        batch_op.drop_column("batch_id")
    op.drop_table("improvement_batches")
