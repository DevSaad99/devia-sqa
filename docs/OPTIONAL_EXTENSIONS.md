# Phase 19 Optional Extension Review

**Review date:** 2026-12-06  
**Baseline:** Next.js + FastAPI + SQLite domain store + separate LangGraph SQLite checkpoints. The local baseline remains the supported/default configuration.

Phase 19 is optional in `plan.md` §14. Each extension below needs a concrete user or integration target before implementation. No extension was selected in the project brief.

| Extension | Current evidence | Design/test gate if selected | Phase 19 status |
|---|---|---|---|
| Semantic cache | Exact cache and input/schema fingerprints already exist in Phase 8. The “architecture patch” referenced by `plan.md` was not included. | Select embedding model and distance/threshold policy; test similar-but-not-equivalent prompts, tenant/session isolation (if added), invalidation and producer provenance; prove exact cache and SQLite workflows stay unchanged. | Deferred pending design target |
| Additional native model adapter | One tested OpenAI-compatible adapter is registered. The brief describes compatible Gemini use; no incompatible endpoint or missing capability was identified. | Name provider and required capability; implement normalized request/error/usage behavior; mock success, timeout, 429, auth, invalid output and limits. | Deferred pending provider gap |
| Approved MCP integration | No MCP tool server or allowlist is configured. Existing public search is behind `ToolGateway`. | Specify read-only server and tool allowlist; test schema, permission denial, timeout, result bounds, audit events, and secret/prompt-injection handling. | Deferred pending allowlist |
| Redis | SQLite plus separate durable graph checkpoints passes local persistence and recovery tests. No multi-worker or shared-cache requirement is specified. | Define the exact shared state that needs Redis; test restart/failover; retain SQLite domain persistence and local no-Redis startup. | Deferred pending operational need |
| Packaging/deployment | The repository documents local development. Neither `docker` nor `podman` was available in the execution environment. Public hosting is listed as optional in the plan. | Select container or deployment target; add manifests and secret/database-volume handling; build and smoke-test in the selected runtime without replacing SQLite. | Blocked on runtime/target |

No provider, database, or deployment dependency was added during this review. See `docs/REQUIREMENT_TRACEABILITY.md` for the Phase 18 status and `docs/SQA_REPORT.md` for the automated evidence.
