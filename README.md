# DEVIA

DEVIA is a local, single-user idea analysis project with a Next.js App Router frontend and FastAPI backend. It includes idea drafts, clarification, analysis, public research, evidence comparison, finding discussion, improvement decisions, version review, readiness scoring, validation actions, provider configuration, and persisted activity. A checkpointed LangGraph workflow connects the full evaluation journey, with deterministic end-to-end coverage and a live Gemini browser smoke through review, revision confirmation, scoring, and completion. Saving and viewing ideas works without provider credentials; model and search features require credentials in the backend environment. See [the SQA report](docs/SQA_REPORT.md) for remaining limits. This project targets local testing and demonstration, not deployment.

## Prerequisites

- Node.js 20.9 or newer and npm.
- Python 3.12 or newer.
- `uv` for reproducible backend dependency installation ([installation guide](https://docs.astral.sh/uv/getting-started/installation/)).

## Start the backend

From the repository root, in one PowerShell window:

```powershell
Set-Location backend
uv sync --locked
uv run alembic upgrade head
uv run python -m app.db.initialize_checkpoints
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Check `http://127.0.0.1:8000/health`; it returns `{"status":"ok","service":"devia-api"}`.

## Start the frontend

From the repository root, in a second PowerShell window:

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:3000`. The frontend health endpoint is `http://127.0.0.1:3000/api/health`.

The `/api/health` route reports the frontend process. The browser-facing `/api/v1/...` paths proxy to FastAPI at `BACKEND_API_BASE_URL` (default `http://127.0.0.1:8000`). The versioned backend health route is `http://127.0.0.1:8000/api/v1/health`. Domain migrations create `../data/devia.db`; the separate `../data/devia_checkpoints.db` file stores LangGraph checkpoints.

## Frontend checks

From `frontend`, run `npm run lint`, `npm run build`, and `npm run test:e2e`. The Playwright suite prepares an ignored dedicated test database and starts FastAPI with `uv`, so run `uv sync --locked` from `backend` first. If Playwright's Chromium is not installed, run `npx playwright install chromium` first. To use an existing Chrome executable instead, set `DEVIA_CHROME_PATH` for the test command.

## Environment template

Copy `.env.example` to `.env` at the repository root to configure the backend. The API key fields are blank; provide a key only in that ignored local file or in the backend process environment. Never put a provider key in the frontend or a `NEXT_PUBLIC_*` variable.

`LLM_PROVIDERS_JSON` accepts a JSON array matching the provider example in `plan.md` §6.2. For local adapter development, a provider can point to a mock server, for example `http://127.0.0.1:8081/v1` while `APP_ENV=development`. Non-local endpoints must use HTTPS. Configure only verified capabilities (`chat`, `json_schema`, `tool_calling`); only the OpenAI-compatible adapter is registered currently. Models with missing keys are reported as disabled by `GET /api/v1/settings/providers`; the UI reports key presence without exposing values. The router and LLMUsageManager provide bounded dispatch, durable session counts, idempotency, usage audit, schema validation, and optional exact caching. Analysis, improvement suggestions, and rubric scoring use the centralized model manager. The product actions are available as separate, saved workflows; the durable LangGraph skeleton does not orchestrate all of them as one job yet. `LLM_EXACT_CACHE_ENABLED` controls whether exact response caching is active.

Clarification questions are deterministic prompts based on unset context fields, limited to five per round. A round is saved locally; each answer, skip, and “I’m not sure” choice stays distinct. No model or search call runs during intake.

The live idea overview can submit a saved draft for structured analysis. Every model call goes through the backend usage manager and bounded router. Analysis stores the draft revision/fingerprint and producer model, and marks missing context/incomplete assessments explicitly. Public research is available through `POST /api/v1/ideas/{id}/research`; it uses the backend-only Tavily adapter, stores source snapshots, and reports empty/unavailable/partial states without implying that a search is exhaustive. Set `TAVILY_API_KEY` in the ignored local `.env` to enable it. Research results and evidence-linked differentiation are available on each saved idea's Research and Differentiation screens. Feature comparisons are entered and confirmed by the user; present/absent alternative cells require a source excerpt. Search and page limits are configured with `RESEARCH_MAX_SEARCHES_PER_RUN`, `RESEARCH_MAX_PAGES_PER_RUN`, and `RESEARCH_TIMEOUT_SECONDS`.

Improvement suggestions use structured output through the same model manager and link to current findings. Accept, reject, or edit each proposal before creating a revision review. Only accepted/edited decision IDs enter a draft. The before/after review remains separate from the working draft until the user explicitly confirms a new immutable version.

Local `.env` files, databases, dependency folders, and caches are ignored by Git.
