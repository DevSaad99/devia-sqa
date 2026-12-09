# Project decisions and assumptions

## Phase 0 — 2026-12-04

- The inspected workspace contained only `AGENTS.md` and `plan.md` and no root `.git` directory or application files. The generated frontend starter's nested Git metadata was removed so it does not create a separate repository inside the project. The root `.gitignore` rules were checked with temporary Git metadata, leaving the project without a newly initialized repository.
- Use npm with its committed `package-lock.json` for the frontend and uv with `pyproject.toml`/`uv.lock` for the backend. `uv` was not installed initially and was installed as a development tool to produce the requested lockfile.
- The available runtime is Node.js 24.14.1 and Python 3.14.2. The backend project declares Python >=3.12 and the generated lockfile is resolved for the current interpreter; use Python 3.12+ when following setup instructions.
- Phase 0 health routes are standalone process checks. The same-origin API proxy belongs to Phase 2, so the frontend does not yet proxy backend API requests.
- No project requirements were changed. Phase 0 intentionally has no database, AI, search, or business behavior.

## Phase 1 — 2026-12-05

- The user explicitly authorized continuing to each next phase after its gate passes. This overrides the default wait rule for this task; phases remain sequential and each gate is checked before advancing.
- The UI uses labeled demo data and shared state previews only. It does not implement API calls or product workflows.
- Next.js uses its Webpack CLI with Tailwind's PostCSS plugin because the Turbopack CSS worker could not start loopback workers in the restricted environment. `prebuild` removes only generated `.next` output to make builds recover from stale Windows build files. This changes the local build path, not the product requirements.
- Phase 1 gate was verified by clean npm install, lint, production build, and four Playwright tests across 13 routes, seven states, keyboard navigation, and desktop/mobile viewports.
- 2026-12-06 revalidation: the full-page screenshots in the desktop/mobile viewport test timed out in Chrome's screenshot protocol. Since the gate is viewport fit, the test now captures the current viewport. The focused test passed (1/1) and the full Playwright suite passed (15/15); no application UI behavior or product requirement changed.

## SQA audit — 2026-12-06

- The 0–18 phase gates have implementation and verification evidence in the repository. The complete §8.1 LangGraph workflow was initially missing and has now been added and verified with deterministic service doubles and a browser entry-flow test. No Phase 19 extension or deployment work is in scope.

## Phase 2 — 2026-12-05

- The first versioned endpoint is `/api/v1/health`, used to validate the shared response, request ID, proxy, and OpenAPI contracts. Product endpoints remain reserved for their later phases.
- The Next.js proxy accepts only versioned relative path segments and forwards a small request-header allowlist to the configured FastAPI base URL. It never forwards browser cookies, authorization headers, or provider credentials.
- Backend HTTP errors use status-based safe messages instead of returning arbitrary exception details. Validation output omits submitted values. The error envelope is declared with Pydantic and included in the current route's OpenAPI responses.
- Phase 2 passed backend contract/OpenAPI tests, frontend lint and production build, and the five-test browser suite including live local FastAPI proxy forwarding. No product requirements changed.

## Phase 3 — 2026-12-05

- Domain persistence uses SQLAlchemy's async SQLite engine and Alembic's sync migration engine against the same domain file. SQLite `PRAGMA foreign_keys=ON` is applied both to application connections and Alembic connections.
- The persistence migration creates the domain table groups named in `plan.md` §10. This is a structural foundation only; later phases add their business operations and integrity behavior.
- LangGraph checkpoint persistence uses the supported `AsyncSqliteSaver` API and a separate file path. Strict MessagePack decoding is enforced and the local example enables it, following the checkpointer package's current security guidance.
- Phase 3 passed migration/reopen/idempotence tests, foreign-key rejection, checkpoint/domain separation checks, Ruff, and lockfile verification. No product requirements changed.

## Phase 4 — 2026-12-05

- A new idea save creates immutable version 1 (`original`) and a separate mutable current draft. Confirmed versions can be appended by later revision workflows; SQLite triggers prohibit updating or deleting any version row.
- Context values use explicit field-level `known`, `not_sure`, or `unset` states. “Not sure” is persisted as a certainty marker without inventing an answer value.
- Create and patch endpoints require `Idempotency-Key`. Draft writes also require `If-Match: "draft-N"`; SQLAlchemy version columns and the server return `409 conflict` for stale edits. The Next.js proxy forwards only the idempotency/concurrency headers needed for these operations and still excludes auth/cookie headers.
- The `ideas` and new/edit screens now use the API client. Analysis screens remain marked sample content. Phase 4 passed backend, frontend, migration, and browser gates without AI keys; no product requirements changed.

## Phase 5 — 2026-12-05

- Added a provider-neutral typed request/response contract, explicit capability/error enums, a deterministic queued mock adapter, and a single-dispatch OpenAI-compatible chat-completions adapter using HTTPX.
- The adapter takes base URL, exact model ID, provider ID, API key, and timeout as explicit configuration. Registry loading, environment/key-present status, URL allowlisting, capability eligibility, routing, and failover are deferred to their planned phases.
- API keys are excluded from config representations. Provider errors contain safe normalized messages and metadata only; raw provider error bodies are not parsed into returned exceptions. This matters because provider body contents and transport exception text may contain key-bearing or private data.
- The contract tests use `httpx.MockTransport`, consistent with HTTPX's documented deterministic test transport. No external provider was contacted and no real credentials were added.
- The final Phase 5 gate passed: six new adapter cases, all 13 backend tests, Ruff check/format, and offline lock verification. The sandbox runner stalled asyncio, so the final checks ran in the approved elevated environment. The brief's requirements are unchanged.

## Phase 6 — 2026-12-05

- `LLM_PROVIDERS_JSON` is validated on the backend using strict Pydantic models. Only the OpenAI-compatible protocol is registered. External endpoints require HTTPS; loopback/local HTTP is allowed in development/test only. Provider IDs and per-provider model IDs must be unique, task entries require chat capability, and optional limits are bounded/positive.
- Standard provider secrets use `SecretStr` settings for the documented environment variables; custom key variable names can resolve from the backend process environment. The status response includes only `key_present`, never the secret or the key variable name. A missing key disables the configured model row without disabling other application features.
- Provider enable state and priority are configured in `LLM_PROVIDERS_JSON` and shown in the model settings screen; this phase does not add settings mutation endpoints. Model health/cooldown will be meaningful after dispatch/routing is implemented.
- The settings page fetches `GET /api/v1/settings/providers` through the existing same-origin proxy. It renders configured model details, key missing/disabled states, and an empty setup prompt.
- Phase 6 passed backend registry/API tests, Ruff and lock checks, frontend lint/build, and all seven E2E tests. The local mock endpoint test used the unchanged OpenAI-compatible adapter. No real provider key was supplied, and no product requirements changed.

## Phase 7 — 2026-12-05

- The router receives validated route candidates and a one-shot dispatcher port. This keeps provider SDK/network dispatch behind the future `LLMUsageManager` application service; graph nodes and feature services will not call adapters directly.
- The cursor is per task/capability pool. Each request attempts each eligible candidate at most once. Model-level rate limits use bounded per-model cooldown; quota/auth errors block an account group for the operation; transient timeout/connection/server/invalid-output failures update a per-model circuit breaker. Invalid requests stop immediately.
- Operation/session dispatch caps and operation timeout are loaded from validated `LLM_MAX_DISPATCHES_PER_OPERATION`, `LLM_MAX_DISPATCHES_PER_SESSION`, and `LLM_OPERATION_TIMEOUT_SECONDS` settings. Defaults match the plan. The current ledger/cooldown/circuit state is in-memory only; durable accounting is deferred to the usage manager/workflow phases.
- Phase 7 passed ten router tests and the full 29-test backend suite, plus Ruff and lockfile checks. The mock A-to-B failover counted both calls. The brief's requirements are unchanged.

## Phase 8 — 2026-12-05

- `LLMUsageManager` now owns the router dispatch port and all adapter calls. It persists operation idempotency, a cross-operation session dispatch counter, and one audit row for each dispatched model with producer, outcome/error category, latency, available usage counts, and safe input/prompt/schema fingerprints.
- The exact cache key is a SHA-256 over canonical typed inputs, required capabilities, tool definitions, output schema, generation settings, prompt/schema version, compatible enabled model pool, and optional source-freshness key. Cache artifacts store validated response/provenance only; no provider key or raw prompt is stored as audit metadata. Cache hits do not reserve a model dispatch.
- A schema-invalid response is a failed dispatch and may route to another eligible model. The successful response and cache artifact retain actual provider, model, and account group; attempts are never merged.
- A new migration adds idempotent operation/counter tables and extends `llm_calls` with nullable fields so existing rows remain intact; a regression test verifies legacy row preservation.
- Phase 8 passed the full 35-test backend suite, Ruff, Alembic head, and lockfile checks. Tests use deterministic fake adapters only. Cursor/cooldown/circuit state remains in memory; product workflow integration is deferred to Phase 9 and later. No requirements changed.

## Phase 9 — 2026-12-05

- The graph skeleton keeps only IDs, a bounded idea/version projection, a fingerprint, completion markers, artifact/budget/attempt placeholders, pause state, and error state in typed checkpoint data. Domain events and node runs remain in the domain database; LangGraph checkpoints remain in their separate supported SQLite store.
- The initial work node is deterministic and injectable for recovery tests. No model provider or search tool is called. Reopening the same graph thread resumes saved state; changed input is rejected and must use a new evaluation thread.
- Phase 9 passed 37 backend tests, Ruff, Alembic head, and lockfile checks. Requirements unchanged.

## Phase 9 §8.1 workflow follow-up — 2026-12-06

- The complete evaluation graph connects the existing services through a typed LangGraph checkpoint and keeps domain data/events in SQLite. Clarification, human review, and explicit revision confirmation are separate persisted pause stages. Only explicitly accepted/edited decisions are passed into revision drafting; confirmation still goes through the existing revision service.
- Full-run research queries use the idea title/type and known region, bounded to one query; unavailable search remains an explicit outcome and does not fabricate source records. Existing feature services continue to own model dispatch through `LLMUsageManager` and research through `ToolGateway`.
- Clarification changes the idea revision, so the same evaluation ID, idempotency key, and thread are retained while the evaluation fingerprint/revision are refreshed. This prevents the analysis service from creating a second evaluation after the clarification pause.
- The synthetic graph gate passed end-to-end, including resumed clarification/review/confirmation, completion events and replay idempotency. A provider-unavailable case persisted its status and completed-node state. Backend suite: 75 passed; deterministic browser suite: 17 passed and 2 opt-in live tests skipped; Ruff, frontend lint/build, migration-head, and lock checks passed.
- A diagnostic command inadvertently included the ignored `.env` Gemini credential in tool output. The user replaced the key before additional live testing. The guarded full-graph browser workflow then passed, including suggestion generation, user decision, revision confirmation, final status and completion event. No key value is recorded here; requirements remain unchanged.

## Phase 10 — 2026-12-06

- Clarification prompts are deterministic and based only on unset fields. Known and already-not-sure fields are not asked again; skipped answers remain unset and may be asked in a later round. Each round is capped at five questions.
- Text context answers and structured budget answers update the working idea context, while the original immutable version remains unchanged. Every question must receive an answer, skip, or not-sure choice before the round is completed. No model or search call is used during intake.
- Phase 10 passed 39 backend tests, Ruff, Alembic head, lockfile checks, frontend lint/build, and all 8 Playwright tests. Requirements unchanged.

## Phase 11 — 2026-12-06

- Structured idea analysis is the first application feature to dispatch a model. It calls only through `LLMUsageManager` and `ModelRouter`, requests strict Pydantic output, and persists actual provider/model attribution. All findings remain marked as AI assessment or assumption; this phase has no research evidence.
- A run stores its draft revision and a canonical SHA-256 input fingerprint. The same idempotency key replays the saved result, and a changed draft revision starts a distinct evaluation. Missing context is recorded separately from model claims.
- A saved information volume under 60 characters (title/type/description/known context) is treated as too sparse for generation and returns an incomplete result. This threshold is an implementation heuristic. Unset and not-sure fields produce deterministic user-provided missing-information findings; skipped answers remain unset.
- No eligible model or failed dispatch persists a safe pause/failure state and factual event. Tests use a mock adapter and no live provider credentials.
- Phase 11 passed 42 backend tests, Ruff, migration-head/lock checks, frontend lint/build, and 8 Playwright tests. Requirements unchanged.

## Phase 12 — 2026-12-06

- Implemented Tavily Search and Extract using HTTPX directly against the official API endpoints, avoiding an additional SDK dependency. The backend keeps `TAVILY_API_KEY` in `SecretStr`; the browser sees only persisted research results. Search requests publication dates and caps the per-call result count at 20.
- Public source URLs are checked for HTTP(S), credentials, private/local IP literals, local hostnames, nonstandard ports, and DNS results outside public IP space before extraction. The application sends the safe URL to Tavily's extraction endpoint rather than opening pages directly; it cannot inspect Tavily's own redirect chain.
- Search/page budgets apply across one idea draft revision. Each actual Tavily search and extraction dispatch has its own `ToolCall` audit row. Results deduplicate by lowercased host/path with query strings and fragments removed; each query-scoped snapshot preserves the original URL.
- Snapshots carry a 30-day freshness deadline, retrieved and known publication timestamps, provider/extraction status, excerpt, and content hash. Empty results mean only “not found in this search.” Failed extraction keeps the search snippet as partial/unverified evidence; unavailable search creates no sources.
- Finding linkage uses token overlap with a basic negation check to expose candidate/supporting/contradicting states. This is an explicit heuristic rather than semantic verification; excerpts and contradictions remain visible for review.
- The Phase 12 gate passed 54 backend tests (12 research-specific), Ruff, migration-head verification (`5f3a2c1d9b70`), and offline lock verification. Tests use fake providers and HTTPX mock transport; no Tavily key or live call was used. Requirements unchanged.

## Phase 13 — 2026-12-06

- The Research screen uses the existing backend API and only renders persisted source results. Query submission and reload cover completed, partial, unavailable, empty, loading, and error outcomes without injecting source text as HTML.
- Differentiation is a user-reviewed matrix. The idea's present/absent cells require user text; a competitor's present/absent cell must cite a snapshot from the latest research query. `unknown` and `not_checked` remain distinct. Source excerpts and retrieval/freshness metadata stay visible with each cited cell.
- Desktop uses a wide table. Phone widths use stacked feature cards so source details and inputs remain usable without document-level horizontal overflow.
- The Phase 13 gate passed 55 backend tests, Ruff check/format, Alembic head (`5f3a2c1d9b70`), and offline lock verification. Frontend lint/build and all 10 Playwright tests passed. The comparison browser test checks no mobile horizontal overflow and both UI workflows use mocked results. No live Tavily key or call was used; requirements unchanged.

## Phase 14 — 2026-12-06

- Existing debate tables were wired to a finding-scoped API. A message can request a saved-record explanation or add user context. These replies use only the selected finding's stored explanation and why-it-matters fields; they do not call a model or display private reasoning.
- Only sources already linked to the selected finding in its latest research query can be attached. Context-only discussion leaves status unchanged. A status transition requires a supporting/contradicting source, explicit user-selected status, rationale of at least 20 characters, and the current finding revision.
- Added an atomic revision-number check and idempotent message key/fingerprint. Stale status changes conflict. Revision history keeps prior/new status, rationale, source IDs, evidence classifications, and user-provided basis. The handler cannot target another finding through a discussion request.
- The Phase 14 gate passed four dedicated API tests and the complete 59-test backend suite, Ruff, Alembic head (`74b2d9c0a1ef`), offline lock verification, frontend lint/build, and all 11 Playwright tests. Requirements unchanged.
- The status gate uses Phase 12's lexical support/contradiction classification; the user remains responsible for confirming that the evidence and rationale justify the requested transition.

## Phase 15 — 2026-12-06

- Added structured improvement suggestion batches routed through the existing centralized model manager. Only current open concerns, risks, and strengths are supplied. Output finding IDs and evidence IDs are validated before persistence, and each saved suggestion records the actual producer and input fingerprint.
- Each suggestion has one current accepted/rejected/edited decision with optimistic revision control. Edited choices require replacement text. Only selected accepted/edited decision IDs are used to create a revision review; rejected and undecided suggestions cannot be included.
- The review stores before/after snapshots plus exact decision, improvement, finding, and evidence IDs. Confirmation rechecks the base version, conditionally marks the review confirmed, and creates a new immutable version. It leaves both the original snapshot and working draft untouched.
- Phase 15 passed 61 backend tests, Ruff check/format, migration head (`b3d4e8f1a602`), offline lock verification, frontend lint/build, and all 12 Playwright tests. Generation tests use a fake model manager; no live model or real key was used. Requirements unchanged.
- Current product choice: the proposed version appends selected changes as a “Planned improvements” section and displays structured change details separately. The user confirms the complete proposed version before it is saved.

## Phase 16 — 2026-12-06

- Formula version `readiness-mean-v1` is the arithmetic mean of the scored 1–5 criteria, rounded to two decimals. Criteria marked not enough information are excluded; if none are scored, the overall result is unavailable. The UI and API describe this as an assessment, not a probability of success.
- At least two validation actions are required when the saved context has a known customer, a known goal, and an open assumption finding. This is a first-pass sufficiency heuristic. When any part is missing, the system records why it did not suggest actions instead of inventing an experiment.
- One run scores all saved versions with the same criteria and formula and is capped at 25 versions to bound model dispatches. A future version beyond that cap requires a separately designed batching workflow. Requirements unchanged.

## Phase 17 — 2026-12-06

- Event delivery uses bounded polling, not Server-Sent Events. The client requests events after its latest durable sequence every three seconds; the read route does not create or resume an evaluation.
- Usage reads each persisted model attempt by joining `llm_calls` to `llm_operations.session_key`, which is the evaluation ID for current analysis/revision feature dispatches. Research tool calls already carry the evaluation ID. Unknown token usage stays unknown; provider errors are represented by normalized error kinds only.
- Resume and cancel controls use the existing LangGraph checkpoint API and require an interrupted user pause. They return a conflict for evaluations without a saved interrupted checkpoint. Requirements unchanged.

## Phase 18 — 2026-12-06

- The performance gate measures local in-process ASGI save/list/version-read requests and excludes environment startup and external waits. The recorded run completed all 30 actions within the three-second limit.
- The security acceptance scan checked common OpenAI-compatible, Google, and Tavily key formats in the built browser bundle, local data, and application source; the blank `.env.example` is checked separately. This is targeted leak detection, not a comprehensive security audit.
- No real provider smoke call was run because no credentials were configured. The five-participant usability study is blocked because no participant group or SQA course setup was available. These limits are explicit in the traceability report. Added global reduced-motion handling during the accessibility gate. Requirements unchanged.

## Phase 19 review — 2026-12-06

- Phase 19 is explicitly optional. The repo already has an exact cache and a working SQLite baseline. No native protocol gap, MCP allowlist, scaling need, or deployment target was identified; Docker/Podman are unavailable in the current environment. The options and their independent test gates are listed in `docs/OPTIONAL_EXTENSIONS.md`.
- Do not add semantic similarity, Redis, native provider SDKs, MCP access, or deployment manifests until their target and boundary are selected. This preserved the tested local baseline pending user direction; no requirement changed.

## Local-use scope — 2026-12-06

- User confirmed the project only needs to run locally for normal to light use and is for testing, not deployment. Do not implement optional Phase 19 extensions, including semantic caching or container packaging. Keep the existing tested Phase 0–18 setup as the intended baseline. Phase 19 is deferred unless the user reopens it.

## QA follow-up — 2026-12-06

- Created the ignored root `.env` by copying `.env.example`; it contains blank placeholders only. No API keys were added.
- The successful analysis UI now displays the recorded producing provider/model, and stale setup copy was corrected. The browser regression test verifies visible findings and provenance.
- Research operations now reuse the current idea/draft analysis evaluation when available, with a per-evaluation idempotency key and request fingerprint. Replays return the saved result; key reuse with a changed payload conflicts. A new migration stores those research request fields.
- The screenshot test waits for idea loading to finish before capturing desktop and mobile states so the images show the actual list/empty state rather than an intermediate spinner.
- Verification on this date: 71 backend tests and 16 Playwright tests passed; Ruff, frontend lint/build, migration head, and offline lock checks passed. The OpenAI-compatible adapter was exercised with HTTPX mock transport; no live provider call was run. Requirements unchanged; the complete §8.1 graph and participant study remain open acceptance items.

## Live local QA follow-up — 2026-12-06

- The user supplied a Gemini API key in the ignored root `.env` and authorized live local QA. The configured model was set to `gemini-3.1-flash-lite` after a safe model-list check showed that the earlier configured model was unavailable. The application did not return the credential. A later diagnostic search accidentally included it in tool output; see the Phase 9 workflow follow-up and rotate it before further live use.
- Live browser QA with synthetic sample data passed analysis, generated improvement suggestions, explicit user acceptance, revision review and confirmation, then five-criterion scoring for both original and confirmed versions. Provider/model provenance was visible in the UI.
- Gemini's OpenAI-compatible endpoint rejected bounded nested JSON schemas with HTTP 400. The adapter now omits size and numeric bound keywords only from Gemini's provider-facing schema; Pydantic still validates all local output constraints. Regression tests cover the improvement and rubric contracts.
- Local-use preference was honored: `LLM_EXACT_CACHE_ENABLED=false`; no container packaging, deployment, or Phase 19 work was started.
- Verification: backend suite 73 passed; Ruff check and format passed; frontend lint and production build passed; deterministic browser suite 16 passed with the opt-in live test skipped; the separate live Gemini browser workflow passed 1/1. The browser test uses `LLM_PROVIDERS_JSON=[]` for the deterministic no-provider suite so a local `.env` cannot change its expected settings.
- Requirements unchanged. The end-to-end §8.1 LangGraph job, five-person usability study, and live Tavily smoke remain open/blocking acceptance items; research integration tests use deterministic results.

## Final local QA update — 2026-12-07

- Re-read `AGENTS.md`, `plan.md`, `IMPLEMENTATION_PLAN.md`, and this decision log before the final local completion audit. Phases 0–18 are recorded complete; Phase 19 and deployment remain deferred under the user's local normal/light-use preference.
- Re-ran `uv run --offline --locked pytest -q`: 75 passed, with 17 upstream LangSmith/Python 3.14 deprecation warnings. The deterministic Playwright run passed 17 tests with the two opt-in live tests skipped. Ruff check/format, Alembic head, offline lock check, frontend lint, and production build passed.
- Ran the opt-in full-graph browser smoke with synthetic idea data and the user-configured Gemini credential. The test passed its safe-pause branch: analysis, improvement generation, explicit decision and revision confirmation succeeded; Gemini returned a server error during final rubric scoring and the confirmed version plus `waiting_for_provider` status were persisted. An earlier live full-graph run completed through final scoring and completion.
- The local Tavily key placeholder is blank, so the app correctly recorded search as unavailable; no live Tavily call was possible. The five-person usability study still requires actual participants and cannot be inferred from automated browser tests.
- No credential values were read into this record or added to source/docs. No application code change was required by this audit; the SQA evidence documents were reconciled to distinguish the earlier full live completion from the latest provider pause.

## Idea-save regression — 2026-12-07

- Local startup initially used Uvicorn before applying the documented Alembic migration and LangGraph checkpoint initialization. The configured domain SQLite file was empty; `GET /api/v1/ideas` returned 500 because its tables did not exist. Ran `uv run alembic upgrade head` and `uv run python -m app.db.initialize_checkpoints`; idea listing then returned 200. The original failed 422 request did not retain a safe field-level diagnosis.
- The validation error envelope already exposed only safe field locations/types, but the frontend discarded those details and showed only “Request validation failed.” The client now maps recognized field paths to plain guidance without echoing values; a Playwright regression test covers an incomplete budget response.
- Focused Playwright checks passed for both validation guidance and create/list/reopen/edit/immutable-original behavior (2 passed). A separate headless browser run against the live localhost app created two clearly labeled QA ideas (minimal required fields and complete budget); both returned 201, appeared in the Ideas list, reopened in edit, and had one persisted original version.
- Targeted ESLint passed for the changed client and UI test files. Full `npm run lint` was attempted but Node ran out of memory while the local development servers were running; the user-facing app's local health and idea-list endpoints returned 200 after migration.

## Assigned test-case rerun — 2026-12-07

- Re-ran the assigned browser workflows against an isolated SQLite database using Playwright/Chromium: 22 passed, 2 opt-in live tests skipped. The separate live Gemini UI test passed; persisted state showed a completed evaluation, all 15 graph nodes succeeded, two improvement suggestions, and completed rubric runs for both versions.
- Re-ran the backend suite: 75 passed with 17 upstream LangSmith/Python 3.14 deprecation warnings. Ruff check/format, Alembic head, offline lock check, frontend lint, and Next.js production build/TypeScript all passed.
- The dated execution report records all 29 assignment cases: 25 Pass, 4 Blocked. Cost-reduction scenarios are not in the approved plan.md scope; the semantic relevance guarantee and five-person usability study remain unverified. Live Tavily and Groq-specific provider checks were unavailable/not configured.
- Playwright HTML reporting and failure-only WebM/trace capture are configured. No FFmpeg conversion was needed. The original DOCX assignment remains unchanged to preserve its layout; the Markdown execution report is the results copy. Requirements unchanged.
