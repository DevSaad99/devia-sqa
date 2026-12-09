# DEVIA Final SQA Completion Checklist

**Audit date:** 2026-12-07  
**Scope:** plan.md Phases 0–18. Phase 19 and deployment are deferred.  
**Interpretation:** Phase status is based on the phase-specific completion gates and repository evidence. A completed phase does not mean every overall product requirement passed; blocked acceptance items are listed below.

## Phase status and evidence

| Phase | Status | Files supporting the phase | Verification supporting Complete |
|---|---|---|---|
| 0 — Foundation | Complete | `README.md`, `.env.example`, `.gitignore`, `backend/app/main.py`, `frontend/app/api/health/route.ts` | Backend TestClient `/health` and `/api/v1/health` returned 200; frontend production build passed and Playwright's web-server health readiness succeeded; `test_example_environment_has_only_blank_secret_placeholders` passed; ignore rules previously verified with temporary Git metadata. |
| 1 — UI shell | Complete | `frontend/app/`, `frontend/components/`, `frontend/lib/navigation.ts`, `frontend/tests/ui-shell.spec.ts` | `npm run lint`; `npm run build`; focused desktop/mobile test passed 1/1; full Playwright suite passed 16/16. Desktop and mobile screenshots wait for saved ideas to load. |
| 2 — API contracts | Complete | `backend/app/schemas/common.py`, `backend/app/core/errors.py`, `backend/app/core/request_id.py`, `frontend/app/api/v1/[...path]/route.ts`, `frontend/lib/api/client.ts`, `backend/tests/test_api_contracts.py` | Full backend suite passed; E2E same-origin proxy/request-ID test passed; frontend lint/build passed. |
| 3 — Persistence | Complete | `backend/app/db/`, `backend/alembic/`, `backend/tests/test_persistence.py` | Persistence tests passed in full suite; `uv run --offline --locked alembic heads` reported one head, `d91f4a6b2c80`; Ruff and lock checks passed. |
| 4 — Idea CRUD and versions | Complete | `backend/app/services/ideas.py`, `backend/app/api/v1/ideas.py`, `backend/tests/test_ideas.py`, `frontend/components/ideas-dashboard.tsx`, `frontend/components/idea-editor.tsx` | Idea API and immutable-version tests passed in full suite; E2E create/reopen/edit/original-snapshot flow passed. |
| 5 — Provider contract and mock | Complete | `backend/app/models/contracts.py`, `backend/app/models/mock.py`, `backend/app/models/openai_compatible.py`, `backend/tests/test_model_adapters.py` | Adapter tests passed, including Gemini schema compatibility with local Pydantic validation, structured output, tool output, timeout, 429, auth redaction and invalid output; live Gemini UI workflow passed. |
| 6 — Provider configuration | Complete | `backend/app/models/registry.py`, `backend/app/api/v1/providers.py`, `backend/tests/test_provider_registry.py`, model-settings UI in `frontend/` | Registry/configuration tests passed in full suite; E2E redacted model settings flow passed; frontend lint/build passed. |
| 7 — Clockwise ModelRouter | Complete | `backend/app/models/router.py`, `backend/tests/test_model_router.py` | Router tests passed in full suite, covering 429 fallback, quota groups, capability filtering, budgets, cooldown/circuit and bounded attempts; Ruff passed. |
| 8 — LLMUsageManager and exact cache | Complete | `backend/app/services/llm_usage.py`, `backend/app/services/model_runtime.py`, `backend/tests/test_llm_usage.py`, migration `backend/alembic/versions/8d2f1a70c4b6_llm_usage_manager.py` | Usage-manager tests passed in full suite, including exact cache hit/miss, idempotency, dispatch accounting, invalid output fallback and provenance; migration head/lock checks passed. |
| 9 — Durable LangGraph workflow | Complete | `backend/app/workflows/evaluation.py`, `backend/app/workflows/skeleton.py`, `backend/app/db/checkpoint.py`, `backend/tests/test_evaluation_workflow.py`, `frontend/tests/ui-shell.spec.ts` | Synthetic full-run traversed clarification, analysis, search, comparison, improvements, rubrics, human review, revision confirmation, completion and replay; provider-unavailable pause persisted safely. A live Gemini browser flow completed through decision, confirmed version, final rubric and workflow completion; a later server error safely paused a repeat run. |
| 10 — Intake and clarification | Complete | `backend/app/services/clarifications.py`, `backend/app/api/v1/clarifications.py`, `backend/tests/test_clarifications.py`, `frontend/components/clarification-panel.tsx` | Clarification persistence, five-question cap, skip/not-sure distinction and no-fabrication tests passed; E2E intake flow passed. |
| 11 — Idea analysis | Complete | `backend/app/services/analysis.py`, `backend/app/api/v1/analysis.py`, `backend/tests/test_analysis.py`, `frontend/components/idea-analysis-panel.tsx` | Full suite includes manager/router/adapter dispatch through a local HTTP mock; opt-in live UI test also completed analysis with Gemini and displayed provider/model attribution. |
| 12 — Research adapter | Complete | `backend/app/services/tool_gateway.py`, `backend/app/services/tavily_adapter.py`, `backend/app/services/research.py`, `backend/tests/test_research.py` | Research tests passed for empty, duplicate, contradictory, unavailable, partial, stale, budget and unsafe URL behavior; new test verifies same-evaluation linkage and replay idempotency. No live provider used. |
| 13 — Research and differentiation UI | Complete | `frontend/components/research-panel.tsx`, `frontend/components/differentiation-panel.tsx`, `backend/app/services/comparison.py`, `frontend/tests/ui-shell.spec.ts` | E2E research-source and evidence-linked comparison tests passed; mobile viewport assertion passed; frontend lint/build passed. |
| 14 — Finding debate | Complete | `backend/app/services/debates.py`, `backend/app/api/v1/debates.py`, `backend/tests/test_debates.py`, `frontend/components/finding-debate-panel.tsx` | Debate tests passed in full suite for finding scope, evidence links, stale revisions, history and idempotency; E2E evidence-linked status flow passed. |
| 15 — Improvements and revision | Complete | `backend/app/services/improvements.py`, `backend/app/api/v1/improvements.py`, `backend/tests/test_improvements.py`, `frontend/components/improvements-panel.tsx`, `frontend/components/revision-review-panel.tsx` | Improvement/revision tests passed; E2E confirmed selected decisions create the immutable version; live Gemini UI workflow generated and accepted a suggestion, then confirmed the revision. |
| 16 — Rubric and validation | Complete | `backend/app/services/rubric.py`, `backend/tests/test_rubric.py`, `frontend/components/rubric-panel.tsx` | Rubric tests passed for the same five criteria and formula; live Gemini scored both original and confirmed versions with five criteria each; E2E comparison/validation flow passed. |
| 17 — Activity and usage | Complete | `backend/app/services/activity.py`, `backend/app/api/v1/activity.py`, `backend/tests/test_activity.py`, `frontend/components/activity-panel.tsx` | Activity tests passed in full suite for event replay, usage/call counts and checkpoint controls; E2E confirmed polling does not start or resume work. |
| 18 — SQA and demo readiness | Complete; credential rotated | `backend/tests/test_sqa_acceptance.py`, `docs/REQUIREMENT_TRACEABILITY.md`, `docs/SQA_REPORT.md`, `frontend/tests/ui-shell.spec.ts` | Current full backend suite: 75 passed; full Playwright: 17 passed, 2 opt-in live tests skipped by default; both feature-level and full-graph Gemini live smokes passed; Ruff check/format and frontend lint/build passed; 30-action performance acceptance passed in the recorded SQA run. |

## Overall requirement checklist

- [x] Local single-user setup; Next.js App Router, React/TypeScript, FastAPI/Pydantic, SQLite/Alembic and separate LangGraph checkpointer are present.
- [x] Ideas save/reopen/edit without provider credentials; original and confirmed snapshots are protected.
- [x] Clarification, analysis, public research, evidence-linked comparison, finding discussion, improvement decisions, revision confirmation, rubric, validation and activity endpoints/screens exist and have deterministic automated tests.
- [x] Model calls use the central manager/router; search calls use ToolGateway; fake providers are used in normal tests.
- [x] `.env.example` contains only blank secret placeholders and `.env` is ignored. A diagnostic search inadvertently included the previous Gemini key in tool output; the user replaced it before later live tests. The app itself does not return credentials; the earlier targeted scan found no patterns in checked bundle, data, and source paths.
- [x] Plan.md §8.1 full graph orchestration passes the synthetic end-to-end gate, including persistence, pause/resume, idempotent replay, and provider/search-unavailable handling.
- [ ] **Blocked:** five-person first-time usability study; participants/course setup were unavailable.
- [x] Live Gemini smoke completed the analysis-to-revision-and-scoring UI path with synthetic QA data.
- [ ] **Blocked:** live Tavily smoke; no search credential is configured.
- [x] Full-graph live Gemini smoke completed once after the user replaced the prior key; a 2026-12-07 guarded repeat passed by verifying safe pause behavior at final scoring after a Gemini server error. Both use synthetic idea data.
- [x] **Deferred by user:** Phase 19 extensions and deployment; no semantic-cache expansion, native adapters, MCP, Redis or packaging was added.

## Current audit checks

- `uv run --offline --locked pytest -q` from `backend/` — **75 passed**, 17 upstream LangSmith/Python 3.14 deprecation warnings.
- `uv run --offline --locked ruff check app alembic tests` from `backend/` — **passed**.
- `uv run --offline --locked ruff format --check app alembic tests` from `backend/` — **passed**, 89 files already formatted.
- `uv run --offline --locked alembic heads` and `uv lock --check --offline` from `backend/` — **passed**, one head `d91f4a6b2c80`, lock resolved.
- `npm run lint` from `frontend/` — **passed** after the Phase 1 test correction.
- `npm run build` from `frontend/` — **passed**, including Next.js TypeScript build.
- `$env:LLM_PROVIDERS_JSON='[]'; npm run test:e2e -- --reporter=line` from `frontend/` — **17 passed, 2 opt-in live tests skipped**; empty provider override keeps the default UI regression deterministic when local `.env` has a provider configured.
- `$env:DEVIA_LIVE_GEMINI_SMOKE='true'; npm run test:e2e -- --grep "configured Gemini provider"` from `frontend/` — **1 passed**, real Gemini analysis, improvement generation, acceptance, revision confirmation and two-version scoring.
- `$env:DEVIA_LIVE_GEMINI_SMOKE='true'; npm run test:e2e -- --grep "checkpointed evaluation completes or pauses safely through the UI" --reporter=line` from `frontend/` — **1 passed on 2026-12-07**; analysis, suggestions and revision confirmation completed, then the test verified persisted provider pause at final scoring. A separate live run completed through final scoring and workflow completion.
- Backend TestClient smoke command — `/health` and `/api/v1/health` both returned HTTP 200.
- Initial browser rerun had four transient browser resource/screenshot errors; the four affected checks passed when isolated, then the complete suite passed 16/16. The screenshot check now waits for dashboard loading to finish.

## Known limitations and defects

- The former local Gemini key appeared in diagnostic output accidentally. The user replaced it before the follow-up full-graph live test, which passed. Never put credentials in tool-search commands or chat.
- The usability study and live Tavily smoke remain blocked as described above; `TAVILY_API_KEY` is blank locally.
- Gemini returned a normalized server error during final scoring on the latest guarded live attempt; the workflow saved `waiting_for_provider`, preserved the confirmed version, and stopped safely. A separate live run had completed earlier. Live provider availability is not guaranteed.
- Research-to-claim matching is lexical with a basic negation heuristic, not semantic fact verification. Tavily's internal redirects are not visible to the backend.
- Local performance measures in-process ASGI and excludes external waits. Secret scans are targeted checks, not a security audit.
- The installed LangSmith package emits 17 Python 3.14 deprecation warnings (`asyncio.iscoroutinefunction`, deprecated for Python 3.16).
- The root workspace has no `.git` directory; current Git status and tracked/untracked classification could not be inspected.

## Local run instructions

Prerequisites: Node.js 20.9+, Python 3.12+, and `uv`.

Backend, from the repository root in PowerShell:

```powershell
Set-Location backend
uv sync --locked
uv run alembic upgrade head
uv run python -m app.db.initialize_checkpoints
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Frontend, from the repository root in a second PowerShell window:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:3000`. Backend health is `http://127.0.0.1:8000/health`; frontend health is `http://127.0.0.1:3000/api/health`. Provider keys are optional for idea storage and viewing. If needed, put them only in the ignored root `.env`; never use frontend or `NEXT_PUBLIC_*` variables.

## Demo walkthrough

1. Start both local services and open the Ideas screen. Show the empty/list state and create an idea.
2. Enter a title, description, customer/goal/context, and at least one “not sure” field. Save, reopen, and edit; verify the original snapshot remains unchanged.
3. Open Clarification. Answer one question, mark another “not sure,” and skip another; show that those states remain distinct.
4. If a compatible model is configured in the backend `.env`, run Analysis and show provenance, confidence/impact, and the actual provider/model. Without a model, show the truthful waiting/unavailable state; do not present mock content as a live result.
5. With Tavily configured, run Research and review source excerpts, retrieval dates and uncertainty. Save a Differentiation entry linked to a source excerpt. Without a key, show the unavailable state.
6. Open one finding’s Debate screen; add context/evidence and show that the action applies only to that finding.
7. Generate Improvements with a model; accept, reject or edit proposals. Create the revision review and explicitly confirm it before showing the new immutable version.
8. Run the Rubric for original and confirmed versions. Explain the deterministic mean as an assessment, not a success probability; open Validation and discuss any suggested assumption tests.
9. Start **Run full evaluation**. Complete clarification if requested, review Activity, research, findings and improvements, record explicit decisions, continue to revision review, confirm, then inspect the saved version and final rubric.
10. Keep the blocked usability study and Tavily smoke visible in the report. Do not claim deployment or unverified live behavior.
