export interface ApiErrorBody {
  code: string;
  message: string;
  details: Record<string, unknown> | null;
}

export interface ErrorEnvelope {
  error: ApiErrorBody;
  request_id: string;
}

export interface HealthResponse {
  status: "ok";
  service: "devia-api";
}

export type Certainty = "known" | "not_sure" | "unset";

export interface TextContextField {
  value: string | null;
  certainty: Certainty;
}

export interface BudgetContextField {
  amount: number | null;
  currency: string | null;
  certainty: Certainty;
}

export interface IdeaContext {
  customer: TextContextField;
  region: TextContextField;
  budget: BudgetContextField;
  goal: TextContextField;
  stage: TextContextField;
  skills_resources: TextContextField;
  constraints: TextContextField;
}

export interface IdeaPayload {
  title: string;
  description: string;
  idea_type: string | null;
  context: IdeaContext;
}

export interface IdeaRecord extends IdeaPayload {
  id: string;
  status: string;
  draft_revision: number;
  created_at: string;
  updated_at: string;
}

export interface IdeaVersionRecord {
  id: string;
  idea_id: string;
  version_number: number;
  parent_version_id: string | null;
  kind: "original" | "confirmed";
  snapshot: Record<string, unknown>;
  confirmed_at: string | null;
  created_at: string;
}

export interface ClarificationQuestion {
  question_id: string;
  field_key: keyof IdeaContext;
  prompt: string;
  why_it_matters: string;
}

export type ClarificationChoice = "answered" | "skip" | "not_sure";

export interface ClarificationAnswerRecord {
  question_id: string;
  choice: ClarificationChoice;
  answer: string | null;
  amount: number | null;
  currency: string | null;
}

export interface ClarificationRoundRecord {
  id: string;
  idea_id: string;
  status: "open" | "complete";
  questions: ClarificationQuestion[];
  answers: ClarificationAnswerRecord[];
}

export interface ClarificationAnswerInput {
  question_id: string;
  choice: ClarificationChoice;
  answer?: string;
  amount?: number;
  currency?: string;
}

export interface AnalysisFindingRecord {
  id: string;
  finding_type: "strength" | "concern" | "risk" | "assumption" | "missing_information";
  title: string;
  explanation: string;
  why_it_matters: string;
  confidence: number | null;
  impact: "low" | "medium" | "high" | "unknown";
  basis: "user_provided" | "research" | "ai_assessment" | "assumption";
  source_ids: string[];
  status: string;
  provenance: Record<string, unknown>;
}

export interface AnalysisRecord {
  evaluation_id: string;
  idea_id: string;
  draft_revision: number;
  status: "completed" | "incomplete" | "waiting_for_provider" | "failed";
  assessment_incomplete: boolean;
  input_fingerprint: string;
  findings: AnalysisFindingRecord[];
  limitations: string[];
  provider_id: string | null;
  model_id: string | null;
}

export interface ResearchSourceRecord {
  id: string;
  title: string | null;
  original_url: string;
  canonical_url: string;
  provider: string;
  retrieved_at: string;
  published_at: string | null;
  extraction_status: "extracted" | "unavailable" | "failed";
  freshness_status: "fresh" | "stale";
  excerpt: string;
  content_sha256: string;
  finding_ids: string[];
  evidence_statuses: Record<string, "candidate" | "supporting" | "contradicting">;
}

export interface ResearchRecord {
  evaluation_id: string;
  query_id: string;
  status: "completed" | "empty" | "unavailable" | "partial";
  message: string;
  sources: ResearchSourceRecord[];
  duplicate_count: number;
  rejected_count: number;
  contradictory_evidence_visible: boolean;
  budgets: Record<string, number>;
}

export type ComparisonStatus = "present" | "absent" | "unknown" | "not_checked";

export interface ComparisonOptionRecord {
  source_id: string | null;
  label: string;
  url: string | null;
  snapshot_id: string | null;
  retrieved_at: string | null;
  excerpt: string | null;
  extraction_status: "extracted" | "unavailable" | "failed" | null;
  freshness_status: "fresh" | "stale" | null;
}

export interface ComparisonEvidenceRecord {
  snapshot_id: string;
  title: string | null;
  url: string;
  retrieved_at: string;
  excerpt: string;
  extraction_status: "extracted" | "unavailable" | "failed";
  freshness_status: "fresh" | "stale";
}

export interface ComparisonCellRecord {
  source_id: string | null;
  subject_label: string;
  status: ComparisonStatus;
  value: string | null;
  basis: "user_provided" | "research" | "unknown" | "unchecked";
  evidence: ComparisonEvidenceRecord | null;
}

export interface ComparisonFeatureRecord {
  key: string;
  cells: ComparisonCellRecord[];
}

export interface DifferentiationRecord {
  evaluation_id: string;
  idea_label: string;
  candidates: ComparisonOptionRecord[];
  features: ComparisonFeatureRecord[];
}

export interface ComparisonEntryInput {
  source_id: string | null;
  status: ComparisonStatus;
  value?: string | null;
  evidence_snapshot_id?: string | null;
}

export interface ComparisonFeatureInput {
  key: string;
  entries: ComparisonEntryInput[];
}

export type FindingStatus = "open" | "discussed" | "addressed" | "dismissed" | "unresolved";

export interface DebateEvidenceRecord {
  snapshot_id: string;
  title: string | null;
  url: string;
  retrieved_at: string;
  excerpt: string;
  support_status: "candidate" | "supporting" | "contradicting";
}

export interface DebateMessageRecord {
  id: string;
  speaker: "user" | "assistant";
  content: string;
  evidence_refs: string[];
  created_at: string;
}

export interface FindingRevisionRecord {
  id: string;
  previous_status: string | null;
  new_status: FindingStatus;
  rationale: string | null;
  source_refs: string[];
  provenance: Record<string, unknown>;
  created_at: string;
}

export interface ImprovementDecisionRecord {
  id: string;
  decision: "accepted" | "rejected" | "edited";
  edited_text: string | null;
  rationale: string | null;
  revision_number: number;
  decided_at: string;
}

export interface ImprovementRecord {
  id: string;
  finding_id: string;
  related_finding_ids: string[];
  title: string;
  proposed_change: string;
  expected_effect: string;
  effort_estimate: string | null;
  tradeoffs: string[];
  assumptions: string[];
  evidence_refs: string[];
  provenance: Record<string, unknown>;
  decision: ImprovementDecisionRecord | null;
}

export interface ImprovementBatchRecord {
  id: string;
  evaluation_id: string;
  status: "completed" | "waiting_for_provider" | "failed";
  limitation: string | null;
  provider_id: string | null;
  model_id: string | null;
  improvements: ImprovementRecord[];
}

export interface RevisionChangeRecord {
  improvement_id: string;
  decision_id: string;
  finding_ids: string[];
  title: string;
  proposed_change: string;
  expected_effect: string;
  effort_estimate: string | null;
  tradeoffs: string[];
  assumptions: string[];
  evidence_refs: string[];
  decision: "accepted" | "edited";
}

export interface RevisionDraftRecord {
  id: string;
  status: "draft" | "confirmed";
  base_version_id: string;
  base_version_number: number;
  selected_decision_ids: string[];
  changes: RevisionChangeRecord[];
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  revision_number: number;
  confirmed_version_id: string | null;
}

export interface FindingDebateRecord {
  finding: AnalysisFindingRecord & {
    revision_number: number;
  };
  thread_id: string | null;
  messages: DebateMessageRecord[];
  history: FindingRevisionRecord[];
  available_evidence: DebateEvidenceRecord[];
}

export interface DebateMessageInput {
  content: string;
  intent: "why" | "context";
  evidence_refs?: string[];
  proposed_status?: FindingStatus | null;
  rationale?: string | null;
  expected_revision?: number | null;
}

export interface ProviderModelStatus {
  provider_id: string;
  protocol: string;
  base_url: string;
  account_group: string;
  priority: number;
  model_id: string;
  enabled: boolean;
  configured_enabled: boolean;
  key_present: boolean;
  disabled_reason: "missing_key" | "disabled_by_config" | null;
  capabilities: string[];
  eligible_tasks: string[];
  max_context_tokens: number | null;
  max_output_tokens: number | null;
  quality_tier: string | null;
}

export class ApiRequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly requestId: string | null,
  ) {
    super(message);
    this.name = "ApiRequestError";
  }
}

function validationMessage(details: Record<string, unknown> | null | undefined): string | null {
  const issues = details?.issues;
  if (!Array.isArray(issues)) return null;

  const messages = new Set<string>();
  for (const issue of issues) {
    if (!issue || typeof issue !== "object") continue;
    const location = (issue as { location?: unknown }).location;
    if (!Array.isArray(location)) continue;
    const path = location.map(String).filter((part) => part !== "body").join(".");

    if (path === "title") messages.add("Enter an idea title of 240 characters or fewer.");
    else if (path === "description") messages.add("Enter an idea description of 20,000 characters or fewer.");
    else if (path === "idea_type") messages.add("Keep the category or type to 80 characters or fewer.");
    else if (path === "context.budget") {
      messages.add("For a known budget, enter both an amount and a 3-letter currency, or mark it “I’m not sure yet.”");
    } else if (path.startsWith("context.")) {
      messages.add("Check the context fields: known values need text, and unset or “I’m not sure yet” fields must not contain text.");
    }
  }

  if (messages.size === 0) return null;
  return `Please check your idea details. ${[...messages].join(" ")}`;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  if (!path || path.startsWith("/") || path.split("/").some((part) => !part || part === "." || part === "..")) {
    throw new TypeError("API paths must be non-empty relative paths under /api/v1.");
  }

  const requestId = crypto.randomUUID();
  const headers = new Headers(init?.headers);
  headers.set("X-Request-ID", requestId);
  if (init?.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");

  let response: Response;
  try {
    response = await fetch(`/api/v1/${path}`, {
      ...init,
      headers,
      cache: "no-store",
    });
  } catch {
    throw new ApiRequestError("The API request could not reach the server.", 0, "network_error", requestId);
  }

  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as ErrorEnvelope | null;
    throw new ApiRequestError(
      (payload?.error?.code === "invalid_input" && validationMessage(payload.error.details)) ||
        payload?.error?.message ||
        "The API request failed.",
      response.status,
      payload?.error?.code ?? "request_failed",
      response.headers.get("x-request-id") ?? payload?.request_id ?? null,
    );
  }

  return (await response.json()) as T;
}

export function getApiHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("health");
}

export function getProviderSettings(): Promise<ProviderModelStatus[]> {
  return apiRequest<ProviderModelStatus[]>("settings/providers");
}

export function listIdeas(): Promise<IdeaRecord[]> {
  return apiRequest<IdeaRecord[]>("ideas");
}

export function getIdea(ideaId: string): Promise<IdeaRecord> {
  return apiRequest<IdeaRecord>(`ideas/${encodeURIComponent(ideaId)}`);
}

export function createIdea(payload: IdeaPayload, idempotencyKey: string): Promise<IdeaRecord> {
  return apiRequest<IdeaRecord>("ideas", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(payload),
  });
}

export function updateIdea(
  idea: IdeaRecord,
  payload: IdeaPayload,
  idempotencyKey: string,
): Promise<IdeaRecord> {
  return apiRequest<IdeaRecord>(`ideas/${encodeURIComponent(idea.id)}`, {
    method: "PATCH",
    headers: {
      "If-Match": `"draft-${idea.draft_revision}"`,
      "Idempotency-Key": idempotencyKey,
    },
    body: JSON.stringify(payload),
  });
}

export function listIdeaVersions(ideaId: string): Promise<IdeaVersionRecord[]> {
  return apiRequest<IdeaVersionRecord[]>(`ideas/${encodeURIComponent(ideaId)}/versions`);
}

export function getOrCreateClarificationRound(ideaId: string): Promise<ClarificationRoundRecord> {
  return apiRequest<ClarificationRoundRecord>(`ideas/${encodeURIComponent(ideaId)}/clarifications`, {
    method: "POST",
  });
}

export function getClarificationRound(roundId: string): Promise<ClarificationRoundRecord> {
  return apiRequest<ClarificationRoundRecord>(`clarifications/${encodeURIComponent(roundId)}`);
}

export function saveClarificationAnswers(
  roundId: string,
  answers: ClarificationAnswerInput[],
): Promise<ClarificationRoundRecord> {
  return apiRequest<ClarificationRoundRecord>(`clarifications/${encodeURIComponent(roundId)}/answers`, {
    method: "PUT",
    body: JSON.stringify({ answers }),
  });
}

export function submitEvaluationClarifications(
  evaluationId: string,
  roundId: string,
  answers: ClarificationAnswerInput[],
): Promise<WorkflowActionResponse> {
  return apiRequest<WorkflowActionResponse>(`evaluations/${encodeURIComponent(evaluationId)}/clarifications`, {
    method: "POST",
    body: JSON.stringify({ round_id: roundId, answers }),
  });
}

export function getLatestAnalysis(ideaId: string): Promise<AnalysisRecord> {
  return apiRequest<AnalysisRecord>(`ideas/${encodeURIComponent(ideaId)}/analysis`);
}

export function submitAnalysis(ideaId: string, idempotencyKey: string): Promise<AnalysisRecord> {
  return apiRequest<AnalysisRecord>(`ideas/${encodeURIComponent(ideaId)}/analysis`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
  });
}

export function getLatestResearch(ideaId: string): Promise<ResearchRecord> {
  return apiRequest<ResearchRecord>(`ideas/${encodeURIComponent(ideaId)}/research`);
}

export function submitResearch(
  ideaId: string,
  query: string,
  idempotencyKey: string,
  findingIds: string[] = [],
): Promise<ResearchRecord> {
  return apiRequest<ResearchRecord>(`ideas/${encodeURIComponent(ideaId)}/research`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ query, finding_ids: findingIds }),
  });
}

export function getDifferentiation(ideaId: string): Promise<DifferentiationRecord> {
  return apiRequest<DifferentiationRecord>(
    `ideas/${encodeURIComponent(ideaId)}/differentiation`,
  );
}

export function saveDifferentiation(
  ideaId: string,
  features: ComparisonFeatureInput[],
): Promise<DifferentiationRecord> {
  return apiRequest<DifferentiationRecord>(
    `ideas/${encodeURIComponent(ideaId)}/differentiation`,
    { method: "PUT", body: JSON.stringify({ features }) },
  );
}

export function getFindingDebate(findingId: string): Promise<FindingDebateRecord> {
  return apiRequest<FindingDebateRecord>(`findings/${encodeURIComponent(findingId)}/debate`);
}

export function submitFindingDebate(
  findingId: string,
  idempotencyKey: string,
  message: DebateMessageInput,
): Promise<FindingDebateRecord> {
  return apiRequest<FindingDebateRecord>(`findings/${encodeURIComponent(findingId)}/debate`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(message),
  });
}

export function getImprovements(ideaId: string): Promise<ImprovementBatchRecord> {
  return apiRequest<ImprovementBatchRecord>(`ideas/${encodeURIComponent(ideaId)}/improvements`);
}

export function generateImprovements(
  ideaId: string,
  idempotencyKey: string,
  count = 6,
): Promise<ImprovementBatchRecord> {
  return apiRequest<ImprovementBatchRecord>(`ideas/${encodeURIComponent(ideaId)}/improvements`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ count }),
  });
}

export function saveImprovementDecision(
  improvementId: string,
  decision: "accepted" | "rejected" | "edited",
  editedText: string | null,
  expectedRevision: number,
): Promise<ImprovementRecord> {
  return apiRequest<ImprovementRecord>(`improvements/${encodeURIComponent(improvementId)}/decision`, {
    method: "PUT",
    body: JSON.stringify({ decision, edited_text: editedText, expected_revision: expectedRevision }),
  });
}

export function createRevisionDraft(
  ideaId: string,
  idempotencyKey: string,
  baseVersionId: string,
  decisionIds: string[],
): Promise<RevisionDraftRecord> {
  return apiRequest<RevisionDraftRecord>(`ideas/${encodeURIComponent(ideaId)}/revision-drafts`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ base_version_id: baseVersionId, decision_ids: decisionIds }),
  });
}

export function getLatestRevisionDraft(ideaId: string): Promise<RevisionDraftRecord> {
  return apiRequest<RevisionDraftRecord>(`ideas/${encodeURIComponent(ideaId)}/revision-drafts/latest`);
}

export interface ConfirmedRevisionResult {
  draft: RevisionDraftRecord;
  confirmed_version_id: string;
  version_number: number;
  confirmed_at: string;
}

export type RubricCriterionKey = "customer_clarity" | "differentiation" | "feasibility" | "budget_fit" | "evidence_strength";

export interface RubricCriterionRecord {
  criterion: RubricCriterionKey;
  score: number | null;
  explanation: string;
  evidence_refs: string[];
  what_improves: string;
}

export interface ValidationActionRecord {
  id: string;
  assumption: string;
  low_cost_test: string;
  expected_observation: string;
  next_decision: string;
  evidence_refs: string[];
  status: string;
  created_at: string;
}

export interface VersionRubricRecord {
  version_id: string;
  version_number: number;
  version_kind: "original" | "confirmed";
  criteria: RubricCriterionRecord[];
  total_score: number | null;
  formula_version: string;
  provider_id: string | null;
  model_id: string | null;
  validation_actions: ValidationActionRecord[];
  limitations: string[];
}

export interface RubricRunRecord {
  run_id: string;
  evaluation_id: string;
  status: "completed" | "partial" | "waiting_for_provider" | "failed";
  formula_version: string;
  formula_description: string;
  limitation: string | null;
  scores: VersionRubricRecord[];
}

export const rubricCriterionLabels: Record<RubricCriterionKey, string> = {
  customer_clarity: "Customer clarity",
  differentiation: "Differentiation",
  feasibility: "Feasibility",
  budget_fit: "Budget fit",
  evidence_strength: "Evidence strength",
};

export function getLatestRubric(ideaId: string): Promise<RubricRunRecord> {
  return apiRequest<RubricRunRecord>(`ideas/${encodeURIComponent(ideaId)}/rubric`);
}

export function scoreIdeaVersions(ideaId: string, idempotencyKey: string): Promise<RubricRunRecord> {
  return apiRequest<RubricRunRecord>(`ideas/${encodeURIComponent(ideaId)}/rubric`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
  });
}

export interface EvaluationStatusRecord {
  evaluation_id: string;
  idea_id: string;
  status: string;
  current_node: string | null;
  budget: Record<string, number | string | boolean | null>;
  dispatch_count: number;
  created_at: string;
  updated_at: string;
}

export interface EvaluationEventRecord {
  id: string;
  sequence_number: number;
  event_type: string;
  summary: Record<string, unknown>;
  created_at: string;
}

export interface EvaluationEventPage {
  evaluation_id: string;
  events: EvaluationEventRecord[];
  next_after: number;
  has_more: boolean;
}

export interface ModelCallRecord {
  id: string;
  attempt_number: number | null;
  provider: string;
  model: string;
  account_group: string | null;
  outcome: string;
  error_kind: string | null;
  latency_ms: number | null;
  usage: Record<string, number>;
  created_at: string;
}

export interface ToolCallRecord {
  id: string;
  tool_name: string;
  outcome: string;
  latency_ms: number | null;
  limits: Record<string, number | string | boolean | null>;
  created_at: string;
}

export interface EvaluationUsageRecord {
  evaluation_id: string;
  status: string;
  dispatch_count: number;
  model_calls: ModelCallRecord[];
  tool_calls: ToolCallRecord[];
  input_tokens: number | null;
  output_tokens: number | null;
  token_total_is_partial: boolean;
  search_calls: number;
  extraction_calls: number;
}

export interface WorkflowActionResponse {
  evaluation_id: string;
  thread_id: string;
  status: string;
  completed_nodes: string[];
  work_result: string | null;
  pending_interrupt: Record<string, unknown> | null;
  idea_id: string | null;
  pause_stage: string | null;
  workflow_mode: "skeleton" | "evaluation";
}

export function startIdeaEvaluation(
  ideaId: string,
  idempotencyKey: string,
): Promise<WorkflowActionResponse> {
  return apiRequest<WorkflowActionResponse>(`ideas/${encodeURIComponent(ideaId)}/evaluations`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
  });
}

export function getEvaluationStatus(evaluationId: string): Promise<EvaluationStatusRecord> {
  return apiRequest<EvaluationStatusRecord>(`evaluations/${encodeURIComponent(evaluationId)}`);
}

export function getEvaluationEvents(evaluationId: string, after = 0): Promise<EvaluationEventPage> {
  return apiRequest<EvaluationEventPage>(`evaluations/${encodeURIComponent(evaluationId)}/events?after=${after}&limit=100`);
}

export function getEvaluationUsage(evaluationId: string): Promise<EvaluationUsageRecord> {
  return apiRequest<EvaluationUsageRecord>(`evaluations/${encodeURIComponent(evaluationId)}/usage`);
}

export function resumeEvaluation(evaluationId: string): Promise<WorkflowActionResponse> {
  return apiRequest<WorkflowActionResponse>(`evaluations/${encodeURIComponent(evaluationId)}/resume`, { method: "POST" });
}

export function cancelEvaluation(evaluationId: string): Promise<WorkflowActionResponse> {
  return apiRequest<WorkflowActionResponse>(`evaluations/${encodeURIComponent(evaluationId)}/cancel`, { method: "POST" });
}

export function confirmRevisionDraft(
  revisionId: string,
  idempotencyKey: string,
): Promise<ConfirmedRevisionResult> {
  return apiRequest<ConfirmedRevisionResult>(`revision-drafts/${encodeURIComponent(revisionId)}/confirm`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
  });
}
