# SQA and Demo Readiness Report

**Date:** 2026-12-07  
**Environment:** Windows workspace, Python 3.14, Node.js/npm, SQLite, local FastAPI + Next.js, offline dependency caches.  
**Scope:** plan.md implementation Phases 0–18. Optional Phase 19 extensions are deferred.

The assigned 29-case test document and the latest isolated reruns are recorded in [TEST_EXECUTION_REPORT_2026-12-07.md](TEST_EXECUTION_REPORT_2026-12-07.md).

## Acceptance result

The automated Phase 18 evidence-collection gate passed. Requirement-by-requirement status and supporting files are in [REQUIREMENT_TRACEABILITY.md](REQUIREMENT_TRACEABILITY.md). The §8.1 LangGraph workflow passes deterministic end-to-end service tests and browser entry-flow coverage. One live Gemini UI run completed the workflow through final scoring. The latest guarded live run passed by verifying a persisted, safe `waiting_for_provider` pause at final scoring after Gemini returned a server error. The five-person usability study and live Tavily smoke remain blocked by unavailable participants and Tavily credentials.

## Checks run

| Check | Command or evidence | Result |
|---|---|---|
| Backend tests, including full workflow, provider-unavailable pause, restart, activity replay, security and performance acceptance | `uv run --offline --locked pytest -q` from `backend/` | **75 passed**, 17 upstream LangSmith Python 3.14 deprecation warnings |
| Python lint | `uv run --offline --locked ruff check app alembic tests` | **Passed** |
| Python formatting | `uv run --offline --locked ruff format --check app alembic tests` | **Passed**, 89 files already formatted |
| Database migration head | `uv run --offline --locked alembic heads` | **Passed**, single head `d91f4a6b2c80` |
| Python lockfile | `uv lock --offline --check` | **Passed** |
| Frontend lint | `npm run lint` from `frontend/` | **Passed** |
| Production build and TypeScript | `npm run build` from `frontend/` | **Passed** |
| End-to-end browser regression | `$env:LLM_PROVIDERS_JSON='[]'; $env:PLAYWRIGHT_HTML_OPEN='never'; npm run test:e2e -- --reporter=html --output=test-results/assignment-final-20261207` from `frontend/` | **22 passed, 2 opt-in live tests skipped**; HTML report at `frontend/playwright-report/index.html`; test DB isolated from normal local data |
| Live Gemini UI workflow | `$env:DEVIA_LIVE_GEMINI_SMOKE='true'; npm run test:e2e -- --grep "configured Gemini provider"` from `frontend/` | **1 passed**; real configured Gemini call completed analysis, generated suggestions, accepted decision, revision confirmation and five-criterion scoring of both versions |
| Live Gemini full-graph workflow | `$env:DEVIA_LIVE_GEMINI_SMOKE='true'; $env:PLAYWRIGHT_HTML_OPEN='never'; npm run test:e2e -- --grep "checkpointed evaluation completes or pauses safely through the UI" --reporter=line --output=test-results/live-gemini-final-20261207` from `frontend/` | **1 passed**; latest isolated synthetic run completed all 15 graph nodes, generated two suggestions, and scored both versions. An earlier guarded run also verified safe persistence when Gemini paused at final scoring. Tavily remained unavailable. |
| Local performance acceptance | 10 idea saves, 10 list reads and 10 immutable version reads through the ASGI API | **30/30 completed within 3 seconds**; maximum 0.0660 seconds; mean save 0.0234 seconds, list 0.0057 seconds, version read 0.0027 seconds |
| Secret template and local secret handling | `test_example_environment_has_only_blank_secret_placeholders`; `.env` and `.env.*` are ignored by `.gitignore` | **Pass, mitigated**; `.env.example` has blank placeholders and the application does not return credentials. A diagnostic search inadvertently included the former local `.env` Gemini key in tool output; the user replaced it before further live-provider use. |
| Credential pattern scan | Scanned `frontend/.next/static`, `data`, `backend/app`, `frontend/app`, and `frontend/components` for common OpenAI, Google, and Tavily key formats | **No matches**; scan reports presence only and withholds match contents |
| Error redaction | `test_generic_http_errors_do_not_echo_provider_or_secret_text`; activity API summary allowlist tests | **Passed** |
| Restart/recovery and limits | `test_checkpoint_restart_resumes_without_repeating_completed_work`, cancel test, model-router 429/exhaustion tests, research budget tests | **Passed** with deterministic local providers; no live API calls |

## Blocked and limited checks

- **Usability:** the specified five first-time participants were not available. This remains a blocked manual study, not a test failure or assumed success.
- **Live Gemini smoke:** both the feature UI path and full graph were verified with synthetic QA data through the browser, same-origin proxy, FastAPI, usage manager/router and OpenAI-compatible adapter. These are functional smoke runs, not load or reliability tests.
- **Live Tavily smoke:** blocked because `TAVILY_API_KEY` is blank in the local environment. Research UI/API tests use deterministic results; the live full-graph run correctly reported search unavailable.
- **Security assurance:** the scan covers common credential formats and the tested response/log pathways. It is not a penetration test, complete secret scanner, or guarantee against all secret leakage.
- **Credential incident:** one diagnostic search inadvertently included the former ignored local `.env` Gemini key in tool output. The user replaced it before the later full-graph smoke; no key value is recorded here.
- **LangGraph integration:** the complete §8.1 path passed deterministic service tests and an opt-in live Gemini browser run, including clarification/review/revision pauses, search unavailable state, final scoring, replay, and persisted completion events.
- **Provider availability:** a later Gemini attempt returned a normalized server error (`server` category) and paused at `waiting_for_provider`. This is a safe failure state; live provider availability is not guaranteed.
- **Gemini schema compatibility:** the adapter removes size/range keywords from Gemini's request schema because that endpoint rejects these constraints at larger nested schemas; Pydantic enforces the full constraints locally on every returned output.
- **Warnings:** 17 deprecation warnings originate from the installed LangSmith package calling `asyncio.iscoroutinefunction`, which Python 3.14 deprecates for removal in Python 3.16.

## Demo guidance

- Start the backend and frontend using the root README. The app works without provider credentials for local idea storage and viewing.
- The user has replaced the exposed Gemini key. Keep credentials only in the ignored root `.env`; never place keys in frontend variables or chat.
- Use the demo routes for clearly labeled illustrative content. Live idea routes use saved local data.
- Keep the blocked usability study and live Tavily check visible in the SQA report. Automated acceptance is not a substitute for the participant study or a live search-provider account check.
- Start **Run full evaluation**. Complete clarification if requested, review persisted Activity events and research/findings, record explicit improvement decisions, continue to revision review, confirm, and verify final rubric/version status.
