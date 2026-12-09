# DEVIA Implementation Plan

This checklist follows `plan.md` §14 and its phase execution rules. The user authorized ordered progression into each next phase after its completion gate passes. Items are checked only after their completion evidence is verified.

## Ordered phase checklist and completion gates

- [x] **Phase 0 — Repository audit and foundation** (§§12–14): record repository state; scaffold Next.js App Router with React and TypeScript and FastAPI; add dependency manifests and lockfiles, blank-placeholder `.env.example`, `.gitignore`, local run README, and health routes. **Gate:** setup instructions start both services; both health checks work without provider keys; `.env`, local databases, and caches are ignored. **Verified 2026-12-04.**
- [x] **Phase 1 — UI shell** (§4): navigation, major screens, shared responsive/accessibility system, and clearly marked mock states. **Gate:** all 13 screens are reachable; loading, empty, partial, error, paused, resumed, and saved states are represented; keyboard and desktop/mobile viewport checks passed. **Verified 2026-12-05.**
- [x] **Phase 2 — API contracts** (§11): Pydantic schemas, stable errors/request IDs, Next.js same-origin proxy, and typed frontend API client. **Gate:** browser calls the backend only through the same-origin route; OpenAPI and written examples share the Pydantic error envelope. **Verified 2026-12-05.**
- [x] **Phase 3 — Persistence** (§10): SQLAlchemy domain models, Alembic migrations, SQLite configuration, and separate supported LangGraph checkpoint persistence. **Gate:** an empty DB migrates twice and reopens; foreign keys reject orphan records; LangGraph checkpoint tables are separate. **Verified 2026-12-05.**
- [x] **Phase 4 — Idea CRUD and versions** (§§3.1, 3.5): create/list/edit/reopen, context and explicit “not sure,” drafts, immutable original and confirmed versions. **Gate:** create/list/edit/reopen works without AI keys; original and confirmed snapshots are protected against update/delete. **Verified 2026-12-05.**
- [x] **Phase 5 — Provider contract and mock** (§§5–6): shared request/response, capability/error types, mock and configurable OpenAI-compatible adapter. **Gate:** contract tests cover success, supported structured/tool output, timeout, 429, auth, and invalid output. **Verified 2026-12-05.**
- [x] **Phase 6 — Provider configuration** (§6): validated registry, capability eligibility, redacted settings/key-present status, enable/order and missing-key behavior. **Gate:** compatible endpoint can be added against a local mock server without business-logic changes. **Verified 2026-12-05.**
- [x] **Phase 7 — Clockwise ModelRouter** (§7): cursor, capability filtering, account grouping, cooldown/circuit state, budgets, deadline and bounded dispatch accounting. **Gate:** 429 moves from A to eligible B, both calls count, exhaustion pauses. **Verified 2026-12-05.**
- [x] **Phase 8 — LLMUsageManager and exact cache** (§§5.3, 7): centralized dispatch, idempotency, exact fingerprints, provenance, schema validation and optional exact cache. **Gate:** compatible repeat reuses exact artifact; changed input/schema misses; producer attribution is correct. **Verified 2026-12-05.**
- [x] **Phase 9 — Durable LangGraph workflow** (§8): retain the verified checkpoint skeleton and add the §8.1 evaluation orchestration across existing feature services, with typed checkpoints, clarification/review/confirmation pauses, explicit resume/cancel, idempotency and factual events. **Gate:** synthetic end-to-end, provider-unavailable, and browser-entry checks passed. **Verified 2026-12-06 follow-up.**
- [x] **Phase 10 — Intake and clarification** (§3.1): context validation, missing-field detection, clarification UI and saved answers. **Gate:** at most five questions; skip/not-sure are distinct; context is not fabricated. **Verified 2026-12-06.**
- [x] **Phase 11 — Idea analysis** (§3.2): structured strengths, concerns, risks, assumptions and unknowns. **Gate:** findings carry provenance/confidence/impact; low-information cases are explicitly incomplete. **Verified 2026-12-06.**
- [x] **Phase 12 — Research adapter** (§9): ToolGateway, Tavily adapter, budgets, snapshots, claim evidence and safe extraction. **Gate:** empty, duplicate, contradictory, unavailable, stale and malicious sources are safely handled and saved. **Verified 2026-12-06.**
- [x] **Phase 13 — Research and differentiation UI** (§§3.3, 4): source cards and evidence-linked feature comparison. **Gate:** every feature is supported, absent, unknown, or unchecked with source and retrieval details. **Verified 2026-12-06.**
- [x] **Phase 14 — Finding debate** (§3.4): finding-scoped discussion, evidence checks, status/history updates and dependency invalidation. **Gate:** cannot alter unrelated findings; stale concurrent updates are rejected; rationale has provenance. **Verified 2026-12-06.**
- [x] **Phase 15 — Improvements and revision** (§3.5): concern-linked suggestions, trade-offs, explicit decisions, selected-set draft/review/confirmation. **Gate:** only accepted/edited changes enter the draft; exact IDs are shown; original remains unchanged. **Verified 2026-12-06.**
- [x] **Phase 16 — Rubric and validation** (§3.6): same five criteria and deterministic formula across versions, with assumption-linked validation steps. **Gate:** formula is consistent and not framed as success probability; two actions are supplied when context permits. **Verified 2026-12-06.**
- [x] **Phase 17 — Activity and usage** (§§4, 7–8, 11): durable event replay, factual progress, calls/switches, usage, pause/resume. **Gate:** reconnect does not restart work and activity reflects persisted calls/limits. **Verified 2026-12-06.**
- [x] **Phase 18 — SQA and demo readiness** (§15): requirement traceability, end-to-end regression, performance, recovery, usability, security and test evidence. **Gate:** every requirement has pass/fail/blocked evidence and known limitations are documented. **Verified 2026-12-06.**
- [ ] **Phase 19 — Optional extensions (deferred by user)** (§§2.2, 13, 14): semantic cache, additional native adapters, approved MCP, Redis, packaging/deployment are not selected for the local normal/light-use target. The tested Phase 0–18 setup remains the intended baseline. **Gate if reopened:** select an extension and target, then verify its independent tests while preserving local SQLite.

## Requirements-to-phase mapping

| Requirement area in `plan.md` | Phase(s) |
|---|---|
| Repository audit, stack foundation, local run and secret-safe setup | 0 |
| Product screens, accessibility, responsive shell and UI states | 1, 13, 17 |
| Typed API, errors, request IDs, same-origin proxy and progress transport | 2, 17 |
| Domain records, SQLite/migrations and durable graph persistence | 3, 9 |
| Idea intake, context certainty, drafts and immutable versions | 4, 10, 15 |
| Model protocol, capability registry, provider configuration, failover, budgets, provenance and usage | 5–8, 17 |
| LangGraph workflow, checkpoints, pauses, resume, cancellation and recovery | 9, 17 |
| Analysis and finding evidence/status | 11, 14 |
| Public research, extraction, evidence safety, comparison and differentiation | 12–13 |
| Improvements, review, confirmation and version comparison | 15–16 |
| Rubric and validation actions | 16 |
| Full SQA acceptance, security, performance and demo evidence | 18 |
| Optional infrastructure/integrations | 19 |

## Assumptions and repository observations

- `AGENTS.md` and `plan.md` are the complete project brief; no external SRS or prior conversation is needed.
- Initial inspection found only those two files, no application/manifests, and no `.git` directory. Git status therefore cannot be reported; there are no existing source files to replace.
- Use npm for the frontend because Node.js and npm are installed. Use `uv` with `pyproject.toml`/`uv.lock` for Python dependency resolution if available; otherwise install or document the required tool without committing machine-specific environments.
- Phase 0 health endpoints are setup checks only. No AI, research, business logic, database schema, or later-phase UI is in scope.
- `.env.example` contains blank credential values only. The local `.env`, data, caches, and virtual environments remain untracked/ignored.

## Phase 0 verification record

- [x] Frontend and backend manifests plus lockfiles are present and resolve reproducibly (`npm ci`, `uv sync --locked`, and `uv lock --check`).
- [x] Next.js app uses App Router, React, and TypeScript; production build succeeds (`npm run build`).
- [x] FastAPI starts locally and `/health` returns success without any provider key.
- [x] Next.js production server starts locally and `/api/health` returns success.
- [x] Ignore rules cover `.env`, local DB/checkpoint files, caches, dependencies, and virtual environments; verified using `git check-ignore --no-index` against the workspace with temporary Git metadata. `.env.example` is exempted.
- [x] README contains exact local setup and run commands for both services.

**Phase 0 status:** Complete. All completion checks were verified. The workspace itself has no root `.git` directory; ignore rules were tested against the real workspace using temporary Git metadata without creating a repository in the project.

**Known setup note:** `npm ci` succeeds but reports peer-resolution warnings because `eslint-config-next`'s bundled ESLint plugins still declare peer ranges ending at ESLint 9 while the current Next.js scaffold declares ESLint 10. The frontend lint and production build both pass; revisit this when the plugin peer ranges are updated.

## Phase 1 verification record

- [x] `npm ci` reproduced the frontend dependency tree from `frontend/package-lock.json` (360 packages added; 0 vulnerabilities; ESLint peer warnings noted below).
- [x] `npm run lint` passed.
- [x] `npm run build` passed using the committed Webpack build script.
- [x] `npm run test:e2e -- --reporter=line` passed (4 browser tests): all 13 direct routes, seven demo states, keyboard skip link, and desktop (1440×900)/mobile (390×844) overflow and mobile navigation checks.
- [x] Browser checks used installed Chrome through `DEVIA_CHROME_PATH`; no live provider or API keys were used.

**Phase 1 status:** Complete. The screens remain mock-only and do not call the backend or implement product behavior.

**Known setup note:** repeated Next.js builds can encounter a transient Windows `EPERM` while creating `.next` type output. A rerun passed after the prebuild cache cleanup. `npm ci` reports current peer-resolution warnings because the Next.js ESLint plugins declare ESLint support through 9 while the project currently resolves ESLint 10; lint and build pass.

**Phase 1 revalidation — 2026-12-06:** the initial full audit run passed 14/15 browser tests; the viewport test timed out while creating full-page screenshots. Changed those evidence screenshots to viewport captures, matching the test's viewport-fit purpose. The targeted layout/navigation test passed (1/1), then the full browser suite passed (15/15).

## Phase 2 verification record

- [x] `uv lock` updated `backend/uv.lock`; `uv sync --locked` installed the resolved test dependencies; `uv lock --check` passed.
- [x] `uv run --locked pytest -q` passed (4 tests covering typed health response, request ID handling, stable not-found envelope, and OpenAPI error schemas).
- [x] `npm run lint` passed.
- [x] `npm run build` passed; output includes the dynamic `/api/v1/[...path]` proxy route.
- [x] `npm run test:e2e -- --reporter=line` passed (5 tests, including FastAPI proxy forwarding and request ID response).
- [x] `docs/api-contracts.md` matches the Pydantic response models and generated OpenAPI schema. Business endpoints remain out of scope until their later phases.

**Phase 2 status:** Complete. The typed client and proxy are ready; Phase 1 demo screens still show mock data.

**Known setup note:** this restricted Windows environment intermittently denied Next.js generated `.next` subdirectory creation with `EPERM`; the successful final build required an approved elevated retry. The workspace-only `UV_CACHE_DIR` was used for dependency resolution because the default uv interpreter cache was inaccessible here.

## Phase 3 verification record

- [x] `uv sync --locked` installed SQLAlchemy asyncio, Alembic, aiosqlite, LangGraph, and the SQLite checkpoint implementation from `uv.lock`; `uv lock --check` passed.
- [x] `uv run --locked alembic heads` reports the single initial domain-schema migration as head.
- [x] `uv run --locked pytest -q` passed (5 tests total; the persistence test upgrades a fresh temporary DB twice, reopens it, verifies `PRAGMA foreign_keys=1`, confirms an orphan insert is rejected, and confirms checkpoint tables are in a different DB file).
- [x] `uv run --locked ruff check app alembic tests` passed.
- [x] `uv run --locked ruff format --check app alembic tests` passed.
- [x] README backend setup includes domain migration and separate checkpoint-store initialization commands.

**Phase 3 status:** Complete. Domain models cover the record groups listed in `plan.md` §10; application CRUD and workflow behavior remain in later phases.

**Known setup note:** Python 3.14 produces 17 upstream LangSmith deprecation warnings during tests (`asyncio.iscoroutinefunction`); tests pass. The default uv cache is inaccessible in this restricted environment, so checks use the ignored workspace `.uv-cache/`.

## Phase 4 verification record

- [x] `uv run --locked pytest -q` passed (7 tests), including create/list/reopen/edit, idempotent create/update replay, mismatched idempotency keys, stale `If-Match` conflict, field-level `not_sure`, immutable original/confirmed version triggers, and migration of existing rows.
- [x] `npm run lint` passed.
- [x] `npm run build` passed with the server-side API proxy and CRUD screens.
- [x] `npm run test:e2e -- --reporter=line` passed (6 browser tests), including all earlier screen/state/keyboard/viewport checks and the full idea create/reopen/edit/original-snapshot workflow.
- [x] `uv run --locked ruff check app alembic tests`, `uv run --locked ruff format --check app alembic tests`, and `uv lock --check` passed.
- [x] API contracts and local setup docs describe idempotency keys, ETag-based draft concurrency, context certainty, and immutable snapshots.

**Phase 4 status:** Complete. Ideas can be saved, reopened, and edited without model or research credentials. Only the working draft changes; version snapshots are protected by database triggers.

**Known setup note:** Phase 4 tests still report 17 upstream LangSmith Python 3.14 deprecation warnings, with no test failures.

## Phase 5 verification record

- [x] `uv lock --offline` updated the runtime dependency group for HTTPX; `uv sync --offline --locked` installed the project from the committed lockfile; `uv lock --offline --check` passed. An online lock attempt could not reach PyPI because DNS is blocked in this environment.
- [x] `uv run --offline --locked pytest -q` passed (13 tests total), including six new provider contract/adapter cases: structured output success and validation, tool-call serialization/parsing, normalized timeout, 429 with `Retry-After`, auth failure with secret/body redaction, unsupported capability, and deterministic mock dispatch.
- [x] `uv run --offline --locked ruff check app/models tests/test_model_adapters.py` and `uv run --offline --locked ruff format --check app/models tests/test_model_adapters.py` passed.
- [x] Adapter tests use HTTPX `MockTransport`; no live provider endpoint or real key was used. HTTPX documents this transport as the intended way to return predetermined responses in tests.
- [x] OpenAI-compatible adapter sends one chat-completions request per call, disables redirects, sets a request timeout, validates structured response models, returns usage/provenance, and normalizes failures without exposing raw provider bodies or keys.

**Phase 5 status:** Complete. Provider contracts, deterministic mock, and one tested OpenAI-compatible adapter are available. Provider registry/configuration, routing/failover, budgets, and centralized usage management remain later phases.

**Known setup note:** Python’s asyncio event loop hangs in the restricted runner even on `asyncio.sleep(0)`; the final test/lint/format/lock verification used the approved elevated runner. Backend tests continue to report 17 upstream LangSmith Python 3.14 deprecation warnings. No live API credentials were used.

## Phase 6 verification record

- [x] Provider registry validation covers supported protocol, HTTPS for non-local endpoints, development/test-only localhost, duplicate IDs, capability/task consistency, and bounded optional token/priority values.
- [x] `GET /api/v1/settings/providers` returns provider/model IDs, protocol, endpoint, account group, priority, enabled/key-present status, capabilities, task eligibility, and optional configured limits; it never returns key values or key-variable values. Missing credentials disable only the affected model. Invalid configuration fails closed with a safe 503 response.
- [x] Model settings UI loads through the same-origin API client and renders loading, error, empty, enabled, key-missing, and disabled states without exposing credentials.
- [x] A registry-configured `http://127.0.0.1` endpoint was exercised against an in-process local mock server using the same OpenAI-compatible adapter; no application business logic changed and no live model service was called.
- [x] Backend `uv run --offline --locked pytest -q` passed (19 tests); `ruff check app alembic tests`, `ruff format --check app alembic tests`, and `uv lock --offline --check` passed.
- [x] Frontend `npm run lint` and `npm run build` passed; `npm run test:e2e -- --reporter=line` passed all 7 browser tests, including the settings page and live same-origin status proxy.
- [x] README and API contract docs explain provider JSON configuration, key placement, endpoint validation, missing-key status, and the fact model routing is not yet active.

**Phase 6 status:** Complete. Provider settings are validated and observable without exposing credentials. Registry loading/configuration is in place; ModelRouter, quota/failover behavior, and centralized dispatch accounting remain later phases.

**Known setup note:** the packaged Playwright Chromium binary was absent; browser checks passed using installed Chrome with `DEVIA_CHROME_PATH`. An initial route-sweep attempt timed out once, then the isolated route sweep and complete seven-test suite passed. The restricted runner still stalls asyncio, so backend verification used the approved elevated runner. The 17 upstream LangSmith Python 3.14 deprecation warnings remain.

## Phase 7 verification record

- [x] Router candidates are built from the validated registry and key-presence booleans, then filtered by enabled/key state, supported protocol, task, and all required capabilities.
- [x] Round-robin cursor is keyed by task/capability pool and synchronized. A model-level 429 cooldown skips that model; `quota_exhausted` and authentication errors block its shared account group; not-found/unsupported entries are skipped. Transient failures update a bounded circuit breaker.
- [x] Configurable defaults match the brief: six dispatches per operation, 25 per session, and a 120-second operation deadline. Each reserved one-shot dispatch counts before invocation. Exhaustion returns a paused outcome with reason and safe attempt metadata.
- [x] `uv run --offline --locked pytest -q` passed (29 tests), including ten router cases for 429 A-to-B fallback and two counted dispatches, quota account grouping, eligibility filtering, clockwise cursor/cooldown, operation/session budgets, deadline, circuit recovery, and stop-on-invalid-request.
- [x] `uv run --offline --locked ruff check app alembic tests`, `uv run --offline --locked ruff format --check app alembic tests`, and `uv lock --offline --check` passed.

**Phase 7 status:** Complete. The router returns the selected response with producer identity and bounded attempt history. It delegates one-shot dispatch through an injected port; the application service that owns this port is introduced in Phase 8.

**Known setup note:** cursor, cooldown/circuit state, and session dispatch ledger are in-memory in this phase; durable usage is part of the usage manager/workflow persistence phases. Backend tests continue to report 17 upstream LangSmith Python 3.14 deprecation warnings.

## Phase 8 verification record

- [x] `LLMUsageManager` is the centralized application dispatch service. It is the router's one-shot dispatch port and is the only application service that calls registered model adapters.
- [x] SQLite now stores idempotent model operations, durable session dispatch counters, and each actual provider attempt with provider/model/account, attempt number, outcome/error kind, latency, usage, and input/prompt/schema fingerprints. A migration extends existing `llm_calls` without losing old rows.
- [x] Exact-cache identity hashes canonical task/messages/capabilities/tools/schema/token settings, prompt/schema versions, compatible provider pool, and optional source freshness. Cache artifacts store the producing provider/account/model and validated response. Identical operations replay idempotently; changed input/schema misses.
- [x] Manager validates structured output before accepting or caching it. Invalid output is counted as a failed attempt and can fall back through the router. Usage token values are recorded only when returned by an adapter.
- [x] `uv run --offline --locked pytest -q` passed (35 tests), including six new manager tests for idempotency replay/conflict, exact cache hit, input/schema misses, schema rejection/fallback with producer provenance, durable session cap, and existing-audit-row migration preservation.
- [x] `uv run --offline --locked ruff check app alembic tests`, `uv run --offline --locked ruff format --check app alembic tests`, `uv run --offline --locked alembic heads`, and `uv lock --offline --check` passed.

**Phase 8 status:** Complete. Model dispatch is centralized, counted, audited, schema-validated, idempotent, and optionally cached by an exact fingerprint. No product workflow dispatch endpoint or graph node is added yet.

**Known setup note:** session dispatch counts and model call audit are durable in SQLite. Router cursor and cooldown/circuit state remain in-memory until workflow/state persistence phases. The backend suite continues to report 17 upstream LangSmith Python 3.14 deprecation warnings.

## Phase 9 verification record

- [x] Added a typed LangGraph state with evaluation/idea/version IDs, context projection and fingerprint, completed nodes, artifact references, budget/attempt placeholders, pause state, and error status.
- [x] The workflow uses the supported SQLite checkpointer in a separate database file; domain status, idempotent node runs, and factual workflow events are stored through SQLAlchemy.
- [x] Pause uses a typed continue/cancel decision. Resume and cancel require a checkpointed interruption. Restarted service objects recover the prior checkpoint; a changed input fingerprint is rejected with guidance to start a new evaluation.
- [x] `uv run --offline --locked pytest -q` passed (37 tests), including new restart/recovery without repeating deterministic work, explicit cancel, saved event sequence, and separate checkpointer/database files.
- [x] `uv run --offline --locked ruff check app alembic tests`, `uv run --offline --locked ruff format --check app alembic tests`, `uv run --offline --locked alembic heads`, and `uv lock --offline --check` passed.

**Phase 9 status:** Complete. The original deterministic skeleton remains available; the full evaluation graph invokes the existing analysis, research, comparison, improvements, rubric, revision, and validation services through their backend service boundaries. User pauses are checkpointed. The full graph has deterministic end-to-end tests; a new live Gemini run through the graph has not been performed in this follow-up.

## Phase 9 §8.1 workflow follow-up — 2026-12-06

- [x] Added `backend/app/workflows/evaluation.py` with typed checkpoint state and graph nodes for idea/context load, clarification, analysis, bounded research planning/execution, evidence linkage, comparison, improvements, initial/final rubric, human review, selected revision, confirmation, validation service results, and completion.
- [x] Added full evaluation start, clarification-submit, resume, and cancel routing. Evaluations retain a single stable idempotency identity across clarification updates; saved node runs and factual events avoid repeating completed work after resume/replay.
- [x] Added UI entry from analysis, evaluation-aware clarification submission, and Activity links/actions for review and continuing the graph.
- [x] `uv run --offline --locked pytest tests/test_evaluation_workflow.py -q` passed (2 tests): complete synthetic traversal through both human pauses and replay, plus persisted provider-unavailable pause. The traversal also exercises unavailable search results without stopping or inventing sources.
- [x] `uv run --offline --locked pytest -q` passed (**75 tests**); Ruff check/format, Alembic head (`d91f4a6b2c80`), and offline lock checks passed.
- [x] `npm run lint` and `npm run build` passed. `$env:LLM_PROVIDERS_JSON='[]'; npm run test:e2e -- --reporter=line` passed (**17 passed, 2 opt-in live tests skipped**), including the full evaluation entry, clarification, and Activity handoff.
- [x] After the user replaced the previously exposed key, one full Gemini browser run completed through suggestions, human review, revision confirmation, final rubric and workflow completion. A later guarded run passed its safe-pause branch after a normalized server error; no unbounded retry was attempted.
- [x] The live test exposed that the same-origin proxy's default 15-second timeout could cut off long graph operations. Evaluation start and revision-confirm routes now have a bounded 180-second timeout; other API requests retain the 15-second limit. Frontend lint, production build, and deterministic browser regression passed after these changes.
- [x] A later live attempt received a normalized Gemini server error. The graph persisted `waiting_for_provider` and stopped safely without inventing results or retrying indefinitely.

**Gate status:** Complete. Both the synthetic workflow gate and the opt-in live full-graph Gemini smoke passed. The user replaced the credential exposed by the earlier diagnostic output before the live run; no credential value is recorded here.

**Known setup note:** backend test runs continue to emit 17 upstream LangSmith Python 3.14 deprecation warnings. Checkpointer resume behavior follows the supported LangGraph API; domain and graph state remain in separate SQLite files.

## Phase 10 verification record

- [x] Context status reports unset and explicitly not-sure fields separately. Deterministic question templates target unset fields only and create no more than five per round.
- [x] Clarification rounds and answers persist in SQLite. Text answers update the associated user context, budget answers require a structured amount and three-letter currency, “not sure” stores an explicit certainty, and skip leaves the field unset. The original version remains unchanged.
- [x] The live `/ideas/{id}/clarification` screen loads/saves through the same-origin API route and renders loading, errors, answer/skip/not-sure states, and persisted responses.
- [x] `uv run --offline --locked pytest -q` passed (39 backend tests), including maximum question count, persistence/replay, not-sure versus skip, no fabricated context, and original snapshot preservation.
- [x] `npm run lint` and `npm run build` passed. `npm run test:e2e -- --reporter=line` passed (8 browser tests), including the full intake save flow.
- [x] `uv run --offline --locked ruff check app alembic tests`, `uv run --offline --locked ruff format --check app alembic tests`, `uv run --offline --locked alembic heads`, and `uv lock --offline --check` passed. Alembic reports `c91e5a4b7d02` as the single head.

**Phase 10 status:** Complete. Clarification prompts are deterministic templates; no model provider or search service is called.

**Known setup note:** backend tests continue to emit 17 upstream LangSmith Python 3.14 deprecation warnings. The production build is required before Playwright because its web server uses `next start`.

## Phase 11 verification record

- [x] Analysis requests use strict structured Pydantic output through `LLMUsageManager` and `ModelRouter`; no feature service or graph node calls provider SDKs directly.
- [x] Each run is tied to the current draft revision and input fingerprint. Idempotency replays the saved run; editing the draft creates a separate evaluation. Persisted findings include type, explanation, why it matters, separate impact/confidence, status, basis, producer provider/model when generated, and source IDs.
- [x] Deterministic missing-context findings are labeled user-provided. Model-generated findings are labeled AI assessment or assumption, with no research IDs. No-search limitations are visible. Low-information drafts and missing/failed provider outcomes persist as incomplete/paused/failed states without generated claims.
- [x] `uv run --offline --locked pytest -q` passed (42 backend tests), including low-information handling, no-provider pause, structured mock dispatch, producer provenance, idempotent replay, and draft-revision isolation.
- [x] `npm run lint` and `npm run build` passed. `npm run test:e2e -- --reporter=line` passed (8 browser tests); after the final backend failure-recording change, the targeted intake/analysis browser flow passed (1 test).
- [x] `uv run --offline --locked ruff check app alembic tests`, `uv run --offline --locked ruff format --check app alembic tests`, `uv run --offline --locked alembic heads`, and `uv lock --offline --check` passed. Alembic reports `91bd7f2a6e30` as the single head.

**Phase 11 status:** Complete. The first-pass low-information threshold is 60 characters across title, type, description, and known context; this is a documented heuristic, not a readiness score. Analysis does not perform public research.

**Known setup note:** backend tests continue to emit 17 upstream LangSmith Python 3.14 deprecation warnings. Real model credentials and live model calls were not used in tests.

## Phase 12 verification record

- [x] Added a bounded ToolGateway and backend-only Tavily Search/Extract adapter. Requests and responses follow Tavily's documented API; tests used deterministic mock providers and no live search call.
- [x] Search and extraction dispatches are recorded separately. Per-draft search/page limits are enforced. Reusing an idempotency key replays saved results; a different payload conflicts.
- [x] Source URLs are normalized and deduplicated. Non-HTTP(S), credential-bearing URLs, local/private IPs, local hostnames, nonstandard ports, and hostnames resolving outside public IP space are rejected before extraction.
- [x] Query-scoped snapshots store original/canonical URLs, title, provider, retrieved/publication dates, extraction state, content hash/excerpt, and a 30-day freshness deadline. Candidate evidence and contradiction signals link to findings and snapshots; all source records remain visible.
- [x] Empty searches report “not found in this search”; unavailable providers and failed extraction persist unavailable/partial states without fabricated sources. Unsafe provider URLs are counted and omitted.
- [x] `uv run --offline --locked pytest -q` passed (54 backend tests), including 12 research-specific cases for empty, duplicate, contradictory, unavailable, stale, unsafe, extraction-failure, API, budget, and call-audit behavior.
- [x] `uv run --offline --locked ruff check app alembic tests` and `uv run --offline --locked ruff format --check app alembic tests` passed.
- [x] `uv run --offline --locked alembic heads` reports `5f3a2c1d9b70` as the single head; `uv lock --offline --check` passed.

**Phase 12 status:** Complete. The backend research API and persisted evidence are in place; the research and differentiation screens remain for Phase 13.

**Known limitations:** Evidence matching uses deterministic token overlap and a basic negation check; it is not semantic fact verification. Tavily fetches page content on its own service, so its internal redirect chain is not visible to this backend. Live Tavily availability, extraction behavior, and quota handling were not exercised without a key.

## Phase 13 verification record

- [x] Added the live Research screen: submit a public query, reload saved results, and show source title/URL, provider, publication/retrieval dates, extraction/freshness state, excerpt, and evidence signals. Empty, unavailable, partial, loading, error, and saved states are visible.
- [x] Added the differentiation matrix with present, absent, unknown, and not-checked states. User-idea present/absent values require user text; competitor present/absent values require a saved excerpt from the latest research run. Cells show source and retrieval details.
- [x] Added mobile stacked comparison cards; desktop retains the side-by-side matrix. The phone-width browser check confirms the page has no horizontal overflow.
- [x] `uv run --offline --locked pytest -q` passed (55 tests); Ruff check and format check passed; Alembic reports `5f3a2c1d9b70` as the single head; `uv lock --offline --check` passed.
- [x] `npm run lint` and `npm run build` passed; `npm run test:e2e -- --reporter=line` passed (10 browser tests), including mocked research-source rendering, evidence-linked comparison save, mobile layout, and navigation.

**Phase 13 status:** Complete. The user reviews and enters feature assessments; the system does not automatically infer competitor feature statuses. No live Tavily calls or keys were used.

**Known limitations:** research and comparison screens depend on saved backend research and the configured Tavily provider. If Tavily is not configured, the UI reports the backend's unavailable state. Feature comparison is user-reviewed; automatic feature matching is not implemented.

## Phase 14 verification record

- [x] Added finding-specific discussion retrieval and submission. “Why” replies summarize the saved explanation and why-it-matters fields; context-only messages never change a finding's status.
- [x] Attached sources must be linked to that finding in its latest research run. A requested status update requires a supporting/contradicting source, a rationale, and the current revision number.
- [x] Status changes use an atomic revision check; stale changes return `409`. Each change stores prior/new status, rationale, source references, evidence classifications, and user-provided provenance. Idempotency keys replay the saved discussion and reject changed request bodies.
- [x] Regression tests verify that unrelated findings remain unchanged, unlinked/candidate evidence cannot change status, concurrent stale updates are rejected, and status history/provenance are retained.
- [x] `uv run --offline --locked pytest -q` passed (59 backend tests); Ruff check and format check passed; Alembic reports `74b2d9c0a1ef` as the single head; `uv lock --offline --check` passed.
- [x] `npm run lint` and `npm run build` passed; `npm run test:e2e -- --reporter=line` passed (11 browser tests), including finding navigation and evidence-linked status submission.

**Phase 14 status:** Complete. Discussion responses are deterministic summaries of saved data; they do not call a model or expose private reasoning. Status transitions are explicit user decisions supported by finding-linked evidence.

**Known limitation:** relevance classification is inherited from Phase 12's lexical evidence matching; it is a review aid and not semantic fact verification. A user confirms the status decision and supplies its rationale.

## Phase 15 verification record

- [x] Added structured improvement generation through `LLMUsageManager`/`ModelRouter`, limited to current open concerns, risks, and strengths. Suggestions persist proposal, expected effect, effort estimate, trade-offs, assumptions, finding/evidence IDs, and actual producer attribution.
- [x] Added explicit accepted/rejected/edited decisions with replacement text for edits and optimistic decision revisions. Suggestions with invalid finding or evidence references are rejected as a batch; missing model setup returns a saved waiting state.
- [x] Revision drafts require the exact selected decision IDs and current base version. The saved before/after view incorporates accepted changes and edited replacement text only. Confirmation creates a new immutable `confirmed` version; original snapshot and editable working draft remain unchanged.
- [x] `uv run --offline --locked pytest -q` passed (61 backend tests); Ruff check/format passed; Alembic reports `b3d4e8f1a602` as the single head; `uv lock --offline --check` passed.
- [x] `npm run lint` and `npm run build` passed; `npm run test:e2e -- --reporter=line` passed (12 browser tests), including suggestion decisions, review, confirmation, and all earlier UI workflows.

**Phase 15 status:** Complete. Tests use a deterministic model-manager fake; no live provider or real key was used. Revision drafts are not applied to the working draft until a confirmed immutable version is saved.

**Known limitations:** suggestion quality and effort estimates depend on the configured model; estimates are labeled. The draft composes selected proposed changes into the description and keeps each change separately linked for review. No provider response is guaranteed.

## Phase 16 verification record

- [x] Original and confirmed saved versions are scored in one run with the same five required criteria. Ratings accept 1–5 or not enough information, plus explanation, evidence references, and improvement guidance.
- [x] `readiness-mean-v1` uses the arithmetic mean of rated criteria rounded to two decimals; unrated criteria are excluded. Formula and assessment-not-probability language are returned by the API and shown in the live comparison UI.
- [x] Practical validation actions persist by version with assumption, low-cost test, observation, next decision, evidence IDs, and status. Insufficient known context produces no fabricated action and records a limitation.
- [x] `uv run --offline --locked pytest -q` passed (64 tests); Ruff check and format passed; Alembic reports `c5e7a1d3f809` as the single head; `uv lock --offline --check` passed.
- [x] `npm run lint` and `npm run build` passed; clean-server Playwright regression passed (13 tests), including the live comparison and validation views and mobile-width overflow check.

**Phase 16 status:** Complete. Tests use a deterministic model-manager fake; no live provider credentials or calls were used.

**Known limitation:** Validation action availability uses a documented heuristic: customer and goal must be known and at least one open assumption must exist. At most 25 saved versions are scored per run to keep dispatches bounded.

## Phase 17 verification record

- [x] Added persisted evaluation status/current node, cursor-based event replay (maximum 100 events per page), and model/tool usage endpoints. Event summaries use a field allowlist; credentials and request bodies are not returned.
- [x] Usage reports each model attempt, provider/model/account group, normalized outcome, latency, known token usage, search/extraction calls, limits, and durable dispatch count.
- [x] Activity screen polls persisted records without starting a job. Reconnecting resumes from the last event sequence. Resume/cancel APIs invoke the saved LangGraph checkpoint and return a conflict when no user pause exists.
- [x] `uv run --offline --locked pytest -q` passed (66 tests); Ruff check and format passed; Alembic reports `c5e7a1d3f809` as the single head; `uv lock --offline --check` passed.
- [x] `npm run lint` and `npm run build` passed; `npm run test:e2e -- --reporter=line --timeout=60000` passed (14 tests), including activity replay, provider switching, explicit resume, and mobile layout.

**Phase 17 status:** Complete. Activity reads persisted audit rows and checkpoint state; it does not start work during page load or polling.

**Known limitation:** Usage totals include provider-reported token counts only; missing values remain unknown and are marked partial. Local run controls operate on the Phase 9 checkpoint workflow and return conflict when no checkpoint is paused for user input.

## Phase 18 verification record

- [x] Added requirement-by-requirement Pass/Blocked traceability with test/file evidence and recorded limitations in `docs/REQUIREMENT_TRACEABILITY.md` and `docs/SQA_REPORT.md`.
- [x] Added a 30-action local save/list/version-read acceptance test; observed 30/30 at or below 3 seconds (max 0.0660 seconds in the recorded run).
- [x] Verified restart/resume/cancel, 429 failover, exhaustion, bounded research dispatch, error redaction, environment placeholders, and common credential-pattern scans in built bundles, local data, and application source.
- [x] Added reduced-motion CSS support and a browser check; the automated UI suite covers keyboard navigation and desktop/mobile layouts.
- [x] `uv run --offline --locked pytest -q -s` passed (69 tests); Ruff check/format passed; Alembic reports `c5e7a1d3f809` as the single head; `uv lock --offline --check` passed.
- [x] `npm run lint` and `npm run build` passed; full Playwright regression passed (15 tests).

**Phase 18 status:** Complete. All Phase 18 automation and documentation gates passed. The live Gemini workflow was exercised; the latest guarded repeat safely paused on a provider server error after revision confirmation. The five-participant usability study and live Tavily smoke remain blocked because participants and a Tavily credential are unavailable, as recorded in the traceability report.

- **2026-12-07 re-verification:** full backend suite passed (75); deterministic Playwright passed (17; two opt-in live tests skipped); Ruff check/format, Alembic head, offline lock check, frontend lint, and frontend production build passed.
- The guarded live Gemini full-graph test passed its safe-pause branch after final scoring returned a provider server error; it preserved the confirmed version and persisted `waiting_for_provider`. A separate live run had already completed end to end. Tavily remains unverified because no credential is configured, and the five-person study remains blocked pending actual participants. See the refreshed SQA report and final checklist.

**Known limitations:** Local performance measurements use in-process ASGI requests and exclude external waits. The key scan covered common provider-key formats but is not a comprehensive security audit. Seventeen upstream LangSmith deprecation warnings remain.

## Phase 19 pre-implementation review

- [x] Reviewed the optional candidates and existing baseline; recorded individual design/test gates in `docs/OPTIONAL_EXTENSIONS.md`.
- [x] Confirmed that exact caching already exists and that SQLite remains the tested default. No native-provider gap, approved MCP allowlist, Redis need, deployment target, or container runtime was specified/available.
- [x] **Phase 19 deferred:** user confirmed no optional extension is needed for the intended local normal/light-use case. No optional extension is marked complete or claimed as implemented.

## Next phase

The core SQA gate is complete. No further implementation phase is currently requested; Phase 19 candidates remain deferred optional scope.
