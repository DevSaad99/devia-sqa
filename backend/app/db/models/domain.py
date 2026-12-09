"""Initial SQLite domain schema aligned with the data groups in plan.md §10."""

from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, new_id, utc_now


class Idea(TimestampMixin, Base):
    __tablename__ = "ideas"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    idea_type: Mapped[str | None] = mapped_column(String(80))
    current_draft: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    status: Mapped[str] = mapped_column(String(40), default="draft", nullable=False)
    draft_revision: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1"), nullable=False
    )

    __mapper_args__: ClassVar[dict[str, Any]] = {"version_id_col": draft_revision}


class IdeaVersion(Base):
    __tablename__ = "idea_versions"
    __table_args__ = (UniqueConstraint("idea_id", "version_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    idea_id: Mapped[str] = mapped_column(
        ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("idea_versions.id")
    )
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class IdeaContext(Base):
    __tablename__ = "idea_context"

    idea_id: Mapped[str] = mapped_column(
        ForeignKey("ideas.id", ondelete="CASCADE"), primary_key=True
    )
    customer: Mapped[str | None] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(String(160))
    budget_amount: Mapped[float | None] = mapped_column(Float)
    budget_currency: Mapped[str | None] = mapped_column(String(3))
    goals: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    resources: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    constraints: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    certainty_status: Mapped[str] = mapped_column(
        String(32), default="unknown", nullable=False
    )
    fields_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, server_default=text("'{}'"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ClarificationRound(TimestampMixin, Base):
    __tablename__ = "clarification_rounds"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    idea_id: Mapped[str] = mapped_column(
        ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    questions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )


class ClarificationAnswer(TimestampMixin, Base):
    __tablename__ = "clarification_answers"
    __table_args__ = (UniqueConstraint("round_id", "question_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    round_id: Mapped[str] = mapped_column(
        ForeignKey("clarification_rounds.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[str] = mapped_column(String(100), nullable=False)
    answer: Mapped[str | None] = mapped_column(Text)
    certainty_status: Mapped[str] = mapped_column(String(24), nullable=False)


class EvaluationSession(TimestampMixin, Base):
    __tablename__ = "evaluation_sessions"
    __table_args__ = (UniqueConstraint("idea_id", "draft_revision", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    idea_id: Mapped[str] = mapped_column(
        ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[str] = mapped_column(
        ForeignKey("idea_versions.id"), nullable=False
    )
    graph_thread_id: Mapped[str] = mapped_column(
        String(160), unique=True, nullable=False
    )
    draft_revision: Mapped[int | None] = mapped_column(Integer)
    idempotency_key: Mapped[str | None] = mapped_column(String(160))
    input_fingerprint: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    budget: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class ExecutionJob(TimestampMixin, Base):
    __tablename__ = "execution_jobs"
    __table_args__ = (UniqueConstraint("evaluation_id", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    claim_owner: Mapped[str | None] = mapped_column(String(160))
    claim_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NodeRun(TimestampMixin, Base):
    __tablename__ = "node_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    node_key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class EvaluationEvent(Base):
    __tablename__ = "evaluation_events"
    __table_args__ = (UniqueConstraint("evaluation_id", "sequence_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class Finding(TimestampMixin, Base):
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    finding_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    impact: Mapped[str | None] = mapped_column(String(32))
    provenance: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    revision_number: Mapped[int] = mapped_column(
        Integer, default=1, server_default=text("1"), nullable=False
    )


class FindingRevision(Base):
    __tablename__ = "finding_revisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(
        ForeignKey("findings.id", ondelete="CASCADE"), nullable=False
    )
    previous_status: Mapped[str | None] = mapped_column(String(32))
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text)
    source_refs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    provenance: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ResearchQuery(TimestampMixin, Base):
    __tablename__ = "research_queries"
    __table_args__ = (UniqueConstraint("evaluation_id", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(160))
    input_fingerprint: Mapped[str | None] = mapped_column(String(64))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )


class Source(TimestampMixin, Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    canonical_url: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    domain: Mapped[str | None] = mapped_column(String(255))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )


class SourceSnapshot(Base):
    __tablename__ = "source_snapshots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    source_id: Mapped[str] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), nullable=False
    )
    research_query_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_queries.id", ondelete="CASCADE")
    )
    original_url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(80), default="tavily", nullable=False)
    published_at: Mapped[str | None] = mapped_column(String(80))
    extraction_status: Mapped[str] = mapped_column(
        String(32), default="unavailable", nullable=False
    )
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    excerpt_text: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    stale_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClaimEvidence(Base):
    __tablename__ = "claim_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(
        ForeignKey("findings.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("source_snapshots.id"), nullable=False
    )
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    support_status: Mapped[str] = mapped_column(String(32), nullable=False)


class ComparisonSubject(TimestampMixin, Base):
    __tablename__ = "comparison_subjects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(240), nullable=False)
    subject_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("sources.id"))


class ComparisonFeature(Base):
    __tablename__ = "comparison_features"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("comparison_subjects.id", ondelete="CASCADE"), nullable=False
    )
    feature_key: Mapped[str] = mapped_column(String(160), nullable=False)
    feature_value: Mapped[str | None] = mapped_column(Text)
    evidence_status: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)


class ImprovementBatch(TimestampMixin, Base):
    __tablename__ = "improvement_batches"
    __table_args__ = (UniqueConstraint("evaluation_id", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_id: Mapped[str | None] = mapped_column(String(128))
    model_id: Mapped[str | None] = mapped_column(String(256))
    limitation: Mapped[str | None] = mapped_column(Text)


class Improvement(TimestampMixin, Base):
    __tablename__ = "improvements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id"), nullable=False)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("improvement_batches.id"))
    title: Mapped[str] = mapped_column(
        String(240), nullable=False, default="Suggested change"
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    expected_effect: Mapped[str] = mapped_column(Text, nullable=False, default="")
    effort_estimate: Mapped[str | None] = mapped_column(Text)
    tradeoffs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    assumptions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    related_finding_ids: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    provenance: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )


class ImprovementDecision(TimestampMixin, Base):
    __tablename__ = "improvement_decisions"
    __table_args__ = (UniqueConstraint("improvement_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    improvement_id: Mapped[str] = mapped_column(
        ForeignKey("improvements.id", ondelete="CASCADE"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    edited_text: Mapped[str | None] = mapped_column(Text)
    rationale: Mapped[str | None] = mapped_column(Text)
    revision_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class RevisionDraft(TimestampMixin, Base):
    __tablename__ = "revision_drafts"
    __table_args__ = (UniqueConstraint("idea_id", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    idea_id: Mapped[str] = mapped_column(
        ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    base_version_id: Mapped[str] = mapped_column(
        ForeignKey("idea_versions.id"), nullable=False
    )
    selected_decision_ids: Mapped[list[str]] = mapped_column(
        JSON, default=list, nullable=False
    )
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    revision_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    confirmed_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("idea_versions.id")
    )
    confirmation_key: Mapped[str | None] = mapped_column(String(160))


class DebateThread(TimestampMixin, Base):
    __tablename__ = "debate_threads"
    __table_args__ = (UniqueConstraint("finding_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(
        ForeignKey("findings.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(40))
    revision_id: Mapped[str | None] = mapped_column(ForeignKey("finding_revisions.id"))


class DebateMessage(Base):
    __tablename__ = "debate_messages"
    __table_args__ = (UniqueConstraint("thread_id", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    thread_id: Mapped[str] = mapped_column(
        ForeignKey("debate_threads.id", ondelete="CASCADE"), nullable=False
    )
    speaker: Mapped[str] = mapped_column(String(24), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_refs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(160))
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class RubricRun(TimestampMixin, Base):
    __tablename__ = "rubric_runs"
    __table_args__ = (UniqueConstraint("evaluation_id", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    limitation: Mapped[str | None] = mapped_column(Text)


class RubricScore(Base):
    __tablename__ = "rubric_scores"
    __table_args__ = (UniqueConstraint("run_id", "version_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[str] = mapped_column(
        ForeignKey("idea_versions.id"), nullable=False
    )
    run_id: Mapped[str | None] = mapped_column(ForeignKey("rubric_runs.id"))
    criteria: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    formula_version: Mapped[str] = mapped_column(String(40), nullable=False)
    total_score: Mapped[float | None] = mapped_column(Float)
    provider_id: Mapped[str | None] = mapped_column(String(128))
    model_id: Mapped[str | None] = mapped_column(String(256))
    input_fingerprint: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class ValidationStep(TimestampMixin, Base):
    __tablename__ = "validation_steps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    rubric_score_id: Mapped[str] = mapped_column(
        ForeignKey("rubric_scores.id", ondelete="CASCADE"), nullable=False
    )
    assumption: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    observation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    next_decision: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_refs: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="proposed", nullable=False)


class Artifact(TimestampMixin, Base):
    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str | None] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE")
    )
    artifact_type: Mapped[str] = mapped_column(String(80), nullable=False)
    cache_identity: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False
    )
    input_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str | None] = mapped_column(String(80))
    schema_version: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ArtifactDependency(Base):
    __tablename__ = "artifact_dependencies"
    __table_args__ = (
        UniqueConstraint("artifact_id", "dependency_type", "dependency_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    artifact_id: Mapped[str] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE"), nullable=False
    )
    dependency_type: Mapped[str] = mapped_column(String(80), nullable=False)
    dependency_id: Mapped[str] = mapped_column(String(160), nullable=False)


class LlmCall(Base):
    __tablename__ = "llm_calls"
    __table_args__ = (UniqueConstraint("operation_id", "attempt_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    operation_id: Mapped[str | None] = mapped_column(
        ForeignKey("llm_operations.id", ondelete="CASCADE")
    )
    attempt_number: Mapped[int | None] = mapped_column(Integer)
    evaluation_id: Mapped[str | None] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE")
    )
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    account_group: Mapped[str | None] = mapped_column(String(160))
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    error_kind: Mapped[str | None] = mapped_column(String(40))
    input_hash: Mapped[str | None] = mapped_column(String(64))
    prompt_version: Mapped[str | None] = mapped_column(String(80))
    schema_version: Mapped[str | None] = mapped_column(String(80))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    usage: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class LlmOperation(TimestampMixin, Base):
    __tablename__ = "llm_operations"
    __table_args__ = (UniqueConstraint("session_key", "idempotency_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_key: Mapped[str] = mapped_column(String(160), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    result_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class SessionDispatchCounter(Base):
    __tablename__ = "session_dispatch_counters"

    session_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    dispatch_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ProviderHealth(Base):
    __tablename__ = "provider_health"
    __table_args__ = (UniqueConstraint("provider", "account_group"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(80), nullable=False)
    account_group: Mapped[str] = mapped_column(String(160), nullable=False)
    health_status: Mapped[str] = mapped_column(String(32), nullable=False)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class ToolCall(Base):
    __tablename__ = "tool_calls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evaluation_id: Mapped[str | None] = mapped_column(
        ForeignKey("evaluation_sessions.id", ondelete="CASCADE")
    )
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    limits: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )


class MutationReceipt(Base):
    __tablename__ = "mutation_receipts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    idempotency_key: Mapped[str] = mapped_column(
        String(160), unique=True, nullable=False
    )
    operation: Mapped[str] = mapped_column(String(120), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), nullable=False)
    response_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
