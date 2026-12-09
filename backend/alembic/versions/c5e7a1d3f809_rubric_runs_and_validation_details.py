"""Persist scoring runs and detailed validation actions."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c5e7a1d3f809"
down_revision: str | None = "b3d4e8f1a602"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rubric_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("evaluation_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("limitation", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["evaluation_id"],
            ["evaluation_sessions.id"],
            name=op.f("fk_rubric_runs_evaluation_id_evaluation_sessions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rubric_runs")),
        sa.UniqueConstraint(
            "evaluation_id", "idempotency_key", name="uq_rubric_runs_eval_key"
        ),
    )
    with op.batch_alter_table("rubric_scores") as batch_op:
        batch_op.add_column(sa.Column("run_id", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("provider_id", sa.String(length=128), nullable=True)
        )
        batch_op.add_column(sa.Column("model_id", sa.String(length=256), nullable=True))
        batch_op.add_column(
            sa.Column("input_fingerprint", sa.String(length=64), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_rubric_scores_run_id_rubric_runs",
            "rubric_runs",
            ["run_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_unique_constraint(
            "uq_rubric_scores_run_id_version_id", ["run_id", "version_id"]
        )
    with op.batch_alter_table("validation_steps") as batch_op:
        batch_op.add_column(
            sa.Column("observation", sa.Text(), server_default="", nullable=False)
        )
        batch_op.add_column(
            sa.Column("next_decision", sa.Text(), server_default="", nullable=False)
        )
        batch_op.add_column(
            sa.Column("evidence_refs", sa.JSON(), server_default="[]", nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("validation_steps") as batch_op:
        batch_op.drop_column("evidence_refs")
        batch_op.drop_column("next_decision")
        batch_op.drop_column("observation")
    with op.batch_alter_table("rubric_scores") as batch_op:
        batch_op.drop_constraint("uq_rubric_scores_run_id_version_id", type_="unique")
        batch_op.drop_constraint(
            "fk_rubric_scores_run_id_rubric_runs", type_="foreignkey"
        )
        batch_op.drop_column("input_fingerprint")
        batch_op.drop_column("model_id")
        batch_op.drop_column("provider_id")
        batch_op.drop_column("run_id")
    op.drop_table("rubric_runs")
