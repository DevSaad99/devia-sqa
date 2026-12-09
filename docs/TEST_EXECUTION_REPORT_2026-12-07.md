# DEVIA Test Execution Report

**Execution date:** 2026-12-07  
**Source assignment:** original Word test-case file in `assignment test case/` (excluded from public repository because its filename contains an identifier)  
**Tested scope:** the existing local DEVIA implementation, based on `AGENTS.md` and `plan.md`; optional Phase 19 and deployment remain deferred.  
**Build:** Next.js 16.5.0, React 19.3.1, Python 3.14, FastAPI, SQLite.  
**Test isolation:** Playwright ran on ports 3100/8100 with `data/devia-e2e.db` and a separate checkpoint DB. The standard browser suite did not reuse or write into the normal local app database.

## Result summary

- Backend: **75 passed**, 17 upstream LangSmith/Python 3.14 deprecation warnings.
- Browser/UI: **22 passed, 2 opt-in live tests skipped** in the deterministic rerun.
- Live AI workflow: **1 passed**; the latest rerun completed all 15 graph nodes using synthetic data. It persisted two suggestions, a confirmed revision, and completed rubric runs for both versions. A separate guarded run also verified safe pause persistence after a provider error.
- Static/build checks: Ruff check and format, Alembic head, offline lock check, frontend lint, and production build **passed**.
- Assignment cases: **25 Pass, 4 Blocked**. Blocked cases are not reported as passed.

The input assignment is preserved unchanged. This report is the dated execution record, avoiding a rewrite of its Word formatting. Automated evidence is in [the Playwright HTML report](../frontend/playwright-report/index.html) and `frontend/test-results/backend-junit.xml` (local test artifacts).

## Functional test cases

| Case | Result | Actual result and evidence |
|---|---|---|
| TC-FR01-01 | Pass | The browser saved an idea with title, description, and type, then reopened it. Saving creates a draft; analysis is a separate action in the approved product flow. Evidence: `ideas save, reopen, and edit without changing the original snapshot`. |
| TC-FR01-02 | Pass | Empty title and empty description are blocked by native required-field validation; no create request is sent. Evidence: `TC-FR01-02 identifies missing title and description before submitting`. |
| TC-FR02-01 | Pass | Customer, region, budget, goal, stage, resources, and constraints survived save, navigation, and reopen. Evidence: `TC-FR02-01 saves and restores every known context field`. |
| TC-FR02-02 | Pass | “Not sure” budget remained `certainty=not_sure`, with null amount/currency after reopen; it was not converted to zero. Evidence: `TC-FR02-02 preserves an unknown budget as not-sure after reopen`. |
| TC-FR03-01 | Pass | Clarification answer, skip, and not-sure choices were stored distinctly and remained tied to the idea. Evidence: `test_clarification_round_is_bounded_and_saves_distinct_choices`; browser clarification test. |
| TC-FR03-02 | Pass | Clarification generation and persistence enforce no more than five questions per round. Evidence: `test_clarification_round_is_bounded_and_saves_distinct_choices`. |
| TC-FR04-01 | Pass | The live full evaluation returned five findings for a sufficiently detailed synthetic idea. Finding counts can vary by model and input. Evidence: live Gemini full-graph run and its persisted node summary. |
| TC-FR04-02 | Pass | Sparse input is saved as an explicitly incomplete assessment without a model call or fabricated assessment findings. Evidence: `test_low_information_analysis_is_saved_as_incomplete_without_model_call`. |
| TC-FR05-01 | Pass | Controlled source fixtures were saved and rendered with source links/excerpts. A live Tavily account call was not part of this pass; see external-service limits. Evidence: `test_research_saves_deduplicated_sources_and_contradictory_evidence`; research-source browser test. |
| TC-FR05-02 | Pass | Empty and unavailable search outcomes were saved without invented competitors or source rows. Evidence: `test_empty_and_unavailable_searches_are_saved_without_sources`; `test_research_api_persists_provider_unavailable_state`. |
| TC-FR06-01 | Pass | The workflow includes the known region in the bounded research plan; controlled research handling preserves the region and sources. A live regional search was unavailable without Tavily credentials. Evidence: full-workflow and research adapter tests. |
| TC-FR06-02 | Pass | Empty/unavailable local search does not add unsupported market statistics; the UI reports unavailable/unknown evidence. Evidence: empty/unavailable research tests. |
| TC-FR07-01 | Pass | User-provided context, AI assessment, assumptions, and sourced research retain distinct provenance; source-backed comparison UI was exercised with fixtures. Evidence: analysis provenance and differentiation browser/API tests. |
| TC-FR07-02 | Pass | Analysis output without source IDs is stored as AI assessment/assumption, not as a researched fact. Evidence: `test_structured_analysis_uses_llm_usage_manager_and_preserves_provenance`. |
| TC-FR08-01 | Blocked | Improvement generation stores effort/trade-offs and uses the saved idea context, but the assignment’s budget-fit expectation has no objective assertion or independent cost estimate in the approved product scope. |
| TC-FR08-02 | Blocked | The assignment requires a “Reduce cost” control and a guaranteed cheaper alternative. That control/behavior is absent and is not specified in `plan.md`; no result is claimed. |
| TC-FR08-03 | Blocked | The assignment requires a “Reduce cost” request with a no-feasible-option response. The control/behavior is absent and is not specified in `plan.md`; no result is claimed. |
| TC-FR09-01 | Pass | Evidence-linked discussion is scoped to the selected finding and recorded with history. Evidence: `test_linked_discussion_evidence_only_changes_status_with_explicit_update`; finding-discussion browser test. |
| TC-FR09-02 | Pass | Unlinked or candidate-only evidence cannot change finding status; unrelated evidence is not attached to another finding. Evidence: `test_status_update_rejects_unlinked_or_candidate_evidence`; finding-discussion browser test. |
| TC-FR10-01 | Pass | Accepted and edited decisions enter the revision draft; rejected decisions are excluded. Evidence: `test_suggestions_decisions_revision_review_and_confirmation_are_exact`. |
| TC-FR10-02 | Pass | Rejected and undecided changes are excluded; revision draft uses only submitted accepted/edited decision IDs. Evidence: improvement/revision service test and browser flow. |
| TC-FR11-01 | Pass | Explicit confirmation created an immutable confirmed version while preserving the original; comparison UI loaded saved rubric/version data. Evidence: improvement revision test; version-comparison browser test; live full graph. |
| TC-FR11-02 | Pass | A revision remains a draft until confirmation and does not replace the original. Evidence: `test_suggestions_decisions_revision_review_and_confirmation_are_exact`. |
| TC-FR12-01 | Pass | Both versions were scored with the five required criteria and explanations. Evidence: `test_same_rubric_scores_original_and_confirmed_and_returns_two_actions`; live full graph. |
| TC-FR12-02 | Pass | The rubric uses the documented mean formula and explicitly says it is not a probability of success. Evidence: rubric test and formula description in API/UI. |
| TC-FR13-01 | Pass | With sufficient context, the rubric returns at least two assumption-specific actions; it returns none rather than inventing steps when context is insufficient. Evidence: rubric tests. |
| TC-FR13-02 | Blocked | The model prompt requests assumption-linked actions, but the backend does not semantically verify that an arbitrary model-provided action is relevant to a particular assumption. This negative relevance guarantee is not proven. |
| TC-FR14-01 | Pass | Saved ideas reopen with their draft and versions; discussion and version history remain available. Evidence: idea CRUD, debate, revision, and browser workflow tests. |
| TC-FR14-02 | Pass | A nonexistent idea shows a not-found message and a route back to Ideas; no other idea is displayed. Evidence: `TC-FR14-02 shows a not-found message for a missing idea`. |

## Non-functional acceptance checks

| Area | Result | Evidence / limitation |
|---|---|---|
| Performance | Pass | The SQA acceptance test runs 30 local save/list/version reads and enforces the 3-second target; the recorded run completed 30/30 under the limit. |
| Security | Pass, targeted | Secret-template, redaction, and browser/provider settings tests passed. This is not a penetration test or comprehensive security audit. |
| Recovery | Pass | Deterministic tests cover checkpoint restart/resume, cancel, retry/failover, exhausted budgets, and saved progress. |
| Usage/search limits | Pass | Router operation/session caps and research search/page budgets are exercised by deterministic tests. |
| Usability | Blocked | The assignment requires five first-time participants; none were available. Automated tests are not substitutes. |
| Live Gemini | Pass | Full graph completed in the isolated browser run with synthetic data. Provider availability can still vary. |
| Live Tavily | Blocked | `TAVILY_API_KEY` is blank locally. Search fixtures cover normal automated tests; external search was not called. |
| Groq-specific live behavior | Blocked | The assignment names Groq, but the configured live provider is Gemini and no Groq credential is configured. The tested shared protocol adapter uses mocks plus Gemini live smoke. |
| Redis/container/deployment | Deferred | The controlling local-use instruction and `plan.md` defer these optional extensions. No Docker, Redis, or deployment setup was added. |

## Commands and results

| Command | Result |
|---|---|
| `uv run --offline --locked pytest -q --junitxml=../frontend/test-results/backend-junit.xml` from `backend/` | **75 passed**, 17 upstream LangSmith deprecation warnings |
| `uv run --offline --locked ruff check app alembic tests` | **Passed** |
| `uv run --offline --locked ruff format --check app alembic tests` | **Passed**, 89 files formatted |
| `uv run --offline --locked alembic heads` | **Passed**, single head `d91f4a6b2c80` |
| `uv lock --offline --check` | **Passed** |
| `npm run lint` from `frontend/` | **Passed** |
| `npm run build` from `frontend/` | **Passed**, Next.js production build and TypeScript |
| `$env:LLM_PROVIDERS_JSON='[]'; $env:PLAYWRIGHT_HTML_OPEN='never'; npm run test:e2e -- --reporter=html --output=test-results/assignment-final-20261207` from `frontend/` | **22 passed, 2 opt-in live tests skipped**; HTML report at `frontend/playwright-report/index.html` |
| `$env:DEVIA_LIVE_GEMINI_SMOKE='true'; $env:PLAYWRIGHT_HTML_OPEN='never'; npm run test:e2e -- --grep "checkpointed evaluation completes or pauses safely through the UI" --reporter=line --output=test-results/live-gemini-final-20261207` from `frontend/` | **1 passed**; latest synthetic-data run completed all 15 graph nodes, two rubric runs, and final status |

The first browser run exposed strict-mode ambiguity in newly added locators; the tests were corrected to select the visible form controls and rerun successfully. No product failure remained in the final deterministic suite. Failure-only Playwright screenshots, WebM videos, and traces are enabled; no FFmpeg installation was required.

## Scope and follow-up

The assignment mentions Vite, Redis, Groq, a “Reduce cost” control, and older SRS terminology. The controlling repository brief specifies Next.js, SQLite for local use, and defers Phase 19 packaging/infrastructure. I did not change the chosen stack or add out-of-plan controls. The blocked cost-control and semantic-relevance cases remain visible above rather than being marked passed.

The Word assignment source still contains the original “Not Executed” fields. This dated report is its execution record; the source file was left untouched to preserve its original formatting.
