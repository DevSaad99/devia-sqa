# API contracts — Phase 2

All versioned application routes use the `/api/v1` prefix and Pydantic response schemas. The backend OpenAPI document at `/docs` declares the shared error envelope for each route. The browser sends requests only to the same-origin Next.js path `/api/v1/...`; the Next.js route handler forwards to `BACKEND_API_BASE_URL`. Provider credentials are never forwarded by the proxy.

## Health

`GET /api/v1/health` returns HTTP 200:

```json
{
  "status": "ok",
  "service": "devia-api"
}
```

The response includes an `X-Request-ID` header. A valid incoming ID matching `[A-Za-z0-9._-]{1,64}` is retained; otherwise the backend generates a UUID. The same ID is returned by the Next.js proxy and attached to errors.

## Error envelope

Errors use this stable shape and do not include provider output, credentials, request bodies, or exception details:

```json
{
  "error": {
    "code": "not_found",
    "message": "Not Found",
    "details": null
  },
  "request_id": "missing-route"
}
```

Known backend codes include `provider_unavailable`, `budget_exhausted`, `invalid_input`, `not_found`, `conflict`, `research_partial`, `request_rejected`, and `internal_error`. The proxy uses `configuration_error` and `service_unavailable` when it cannot reach FastAPI. Validation issues report field locations and error types without echoing submitted values. Future mutation routes must specify idempotency and concurrency behavior before they are added.

## Current routes

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Verify the backend and same-origin proxy contract |
| `POST` | `/api/v1/ideas` | Create a local draft and its immutable original snapshot |
| `GET` | `/api/v1/ideas` | List saved drafts |
| `GET` | `/api/v1/ideas/{id}` | Reopen a saved draft |
| `PATCH` | `/api/v1/ideas/{id}` | Update the working draft with optimistic concurrency |
| `GET` | `/api/v1/ideas/{id}/versions` | Read immutable original/confirmed versions |
| `GET` | `/api/v1/versions/{id}` | Read one immutable version snapshot |
| `GET` | `/api/v1/settings/providers` | Read provider/model configuration with redacted key-present status |
| `GET` | `/api/v1/ideas/{id}/context-status` | List unset and explicitly not-sure intake fields |
| `POST` | `/api/v1/ideas/{id}/clarifications` | Return the current open round or create up to five deterministic questions |
| `GET` | `/api/v1/clarifications/{round_id}` | Reopen the saved questions and answers |
| `PUT` | `/api/v1/clarifications/{round_id}/answers` | Save one answer/skip/not-sure choice per question and update draft context |
| `GET` | `/api/v1/ideas/{id}/analysis` | Read the latest saved analysis for a draft |
| `POST` | `/api/v1/ideas/{id}/analysis` | Analyze the current saved draft through the backend model usage manager |
| `POST` | `/api/v1/ideas/{id}/evaluations` | Start or reopen an idempotent full evaluation on the saved idea; pauses if clarification or review is needed |
| `POST` | `/api/v1/evaluations/{id}/clarifications` | Save the current workflow's answers and resume its checkpoint |
| `POST` | `/api/v1/evaluations/{id}/resume` | Continue an interrupted user pause in the saved workflow |
| `POST` | `/api/v1/evaluations/{id}/cancel` | Cancel an interrupted user pause in the saved workflow |
| `GET` | `/api/v1/evaluations/{id}` | Read persisted evaluation state and current pause/status |
| `GET` | `/api/v1/evaluations/{id}/events` | Replay factual progress events after a sequence number |
| `GET` | `/api/v1/evaluations/{id}/usage` | Read persisted model/search attempts and known usage |
| `GET` | `/api/v1/ideas/{id}/research` | Read the latest saved search and source snapshots |
| `POST` | `/api/v1/ideas/{id}/research` | Run a bounded Tavily search/extract request and persist source snapshots and candidate evidence |
| `GET` | `/api/v1/ideas/{id}/differentiation` | Read candidate sources and the saved feature comparison matrix |
| `PUT` | `/api/v1/ideas/{id}/differentiation` | Save user-reviewed feature values and required source excerpts |
| `GET` | `/api/v1/findings/{id}/debate` | Read one finding, its discussion, eligible linked evidence, and status history |
| `POST` | `/api/v1/findings/{id}/debate` | Add a finding-scoped message and, when supported by linked evidence, record an explicit status decision |
| `GET` | `/api/v1/ideas/{id}/improvements` | Read the latest suggestion batch and explicit decisions for the current analysis |
| `POST` | `/api/v1/ideas/{id}/improvements` | Generate concern-linked suggestions through the backend model usage manager |
| `PUT` | `/api/v1/improvements/{id}/decision` | Save an accept/reject/edit decision with optimistic revision control |
| `POST` | `/api/v1/ideas/{id}/revision-drafts` | Build a before/after draft from the exact accepted and edited decision IDs |
| `GET` | `/api/v1/ideas/{id}/revision-drafts/latest` | Read the latest review draft |
| `GET` | `/api/v1/revision-drafts/{id}` | Reopen a saved review draft |
| `POST` | `/api/v1/revision-drafts/{id}/confirm` | Explicitly save a new immutable confirmed version |

`POST /ideas` requires `Idempotency-Key`; repeating the same key and body returns the original response, while reusing the key for different content returns `409 conflict`. `PATCH /ideas/{id}` requires both `Idempotency-Key` and an `If-Match` value such as `"draft-2"`. Successful writes return an `ETag` with the new draft revision. Stale revisions return `409 conflict`. The initial save creates version 1 with kind `original`; edits affect only the working draft. Version rows are protected from update and delete by SQLite triggers.

`POST /ideas/{id}/evaluations` also requires `Idempotency-Key`. Its checkpoint thread, evaluation ID, and idempotency key are retained when clarification answers update the working draft revision. Human review and revision confirmation are explicit checkpointed pauses; only accepted or edited decisions are used to draft a revision, and a confirmed version is saved through the confirmation endpoint before final scoring continues. Resume/cancel apply only to a saved interrupted checkpoint. Provider/search unavailability remains visible in persisted status and events.

In local use, the Next.js same-origin proxy allows up to 180 seconds for `POST /ideas/{id}/evaluations` and `POST /revision-drafts/{id}/confirm`, because these can perform several bounded model operations before returning. Other proxied requests keep a 15-second timeout.

Context fields support `known`, `not_sure`, and `unset` certainty. A not-sure or unset value has no stored answer text/amount, so it remains distinguishable from known input and blank context.

Clarification rounds are generated deterministically from unset context fields, limited to five questions, and stored with their answer history. Known fields and fields already marked not-sure are not re-asked. Each question must receive an answer, skip, or not-sure choice before the round is saved. Skipped values remain unset; not-sure values remain explicitly not-sure. Answer submissions are idempotent after completion; a changed submission conflicts. This Phase 10 intake does not call an AI provider.

`POST /ideas/{id}/analysis` requires `Idempotency-Key`. Each saved analysis is tied to the current draft revision and a SHA-256 fingerprint of its user-provided input. All model dispatch goes through `LLMUsageManager` and `ModelRouter`. If input is too sparse or no configured model completes the request, the API persists an incomplete/waiting result and factual event rather than fabricating generated findings. Phase 11 analysis has no external research sources; market and competitor claims are shown as unverified.

`POST /ideas/{id}/research` requires `Idempotency-Key` and accepts a `query` plus optional finding IDs. Search and extraction are dispatched through `ToolGateway` to the backend-only Tavily adapter. Missing credentials and provider errors are saved as unavailable results without invented sources. Results are deduplicated by normalized URL, stored with query-scoped snapshots and a 30-day freshness deadline, and bounded by per-draft search/page limits. Claim linkage uses conservative lexical overlap and a negation check; it is a candidate evidence aid, not semantic verification. Public HTTP(S) URLs are required and obvious local/private IP destinations, credentials, nonstandard ports, and local hostnames are rejected before Tavily extraction. An empty search means only that no sources were found in that search.

Differentiation features are user-entered and saved against the latest research run. Each comparison has a cell for the idea and selected alternatives. Idea values marked present/absent require a user-provided description; alternative values marked present/absent require a snapshot excerpt from that alternative in the latest research run. Unknown and not-checked cells do not accept evidence references. The API rejects source/snapshot IDs outside that latest run.

Finding discussions are addressed by finding ID, so a request can only update that finding. Discussion writes require `Idempotency-Key`; replaying the same key/body returns the saved thread, while reusing a key for another body conflicts. Users may ask why a finding was raised or record context. Plain discussion never changes finding status. A requested status change must include the current `expected_revision`, a rationale, and evidence already classified as supporting or contradicting that finding in its latest research run. Concurrent stale status updates return `409`; successful status changes increment the finding revision and record user-provided rationale, source IDs, and evidence classifications in history. Assistant replies summarize the saved finding and the explicit user's decision; no private reasoning is exposed and the service does not independently judge source truth.

Improvement generation uses `LLMUsageManager` and `ModelRouter` with structured output. Each suggestion names one or more current findings and can cite only evidence already linked to them; provider/model attribution is persisted. Accept, reject, and edit decisions are separate user actions. Revision drafts require the exact IDs of accepted or edited decisions and the latest base version. The before/after review preserves the working draft; confirmation creates a new immutable `confirmed` version and never updates the original snapshot. Rejected and undecided suggestions cannot enter the revision.

Evaluation, research, revision generation/confirmation, and provider dispatch endpoints listed in `plan.md` §11 are introduced by their later implementation phases.

## Provider settings

`GET /api/v1/settings/providers` returns configured provider/model IDs, protocol, base URL, account group, order, enabled status, key-present status, capabilities, task eligibility, and optional safe limits. It never returns API key values or the environment-variable value. A configured model with a missing key reports `enabled: false` and `disabled_reason: "missing_key"`; a deliberately disabled entry reports `disabled_by_config`. Malformed or unsafe configuration returns the standard safe 503 error. Configuration is loaded from backend `LLM_PROVIDERS_JSON` and backend key variables. This endpoint is status-only: model dispatch/routing is introduced in later phases.
