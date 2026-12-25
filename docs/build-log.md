# Build log

Project: Healthcare Emergency Coordination Platform (Chapter 44). Synthetic data only. Not production ready.
Brief: `prds/projects/IMPLEMENTATION-BRIEF.md`. Source PRD: `prds/Chapter_44_healthcare-emergency-coordination-platform.md`.

## Phases

| Phase | Outcome | Evidence |
|---|---|---|
| 1. Reconnaissance and design | Ports 3044/8044/5544/9044; one repository; modular monolith; LangGraph chosen for the orchestrator with PostgreSQL checkpoints; Redis not added | This log, `docs/architecture.md` |
| 2. Domain foundation | Pydantic schemas, state machines, SQLAlchemy 2 models, Alembic migrations `0001_core_schema` and `0002_pgvector_chunks`, synthetic fixture, idempotent seeder | `backend/app/domain`, `backend/app/db`, `backend/alembic` |
| 3. Agents and orchestrator | Six agents (one file each); LangGraph graph with checkpoints, pause, resume, cancel and node timeouts; deterministic fake LLM | `backend/app/agents`, `backend/app/workflows` |
| 4. Tools and MCP | Allowlisted tool registry; approval-gated mutation tools; MCP server with five allowlisted tools, guards and tests | `backend/app/tools`, `mcp_server/` |
| 5. User experience | React UI with domain menus and the mandated Knowledge Base; inline SVG infographic; Recharts; animations with reduced-motion support | `frontend/` |
| 6. Evaluation and operations | Golden dataset, failure injection, Compose health checks, Prometheus metrics, OTel spans, JSON logs | `backend/tests/eval`, `backend/tests/failure`, `docker-compose.yml` |
| 7. Release checks | Clean container builds, ruff lint of backend code (2 C408 style findings remain in tests, not auto-fixed), Bicep build, screenshots from the running app | `docs/test-report.md` |

## Decisions

- **Orchestrator.** LangGraph runs the seven nodes. Each node wrapper reads the run's control flag, runs the agent
  under `GRAPH_NODE_TIMEOUT_SECONDS`, then writes a checkpoint (completed nodes, outputs, actions) to `workflow_runs`.
  PostgreSQL is the source of truth, so LangGraph's own checkpointer is not used. `langgraph-checkpoint-postgres` could
  replace this later.
- **Pause and resume.** Pause and cancel are honoured at node boundaries. Resume skips completed nodes and reuses their
  outputs. A resumed run keeps its original `as_of` clock.
- **Approvals.** Bound to action, requester, parameter hash and expiry. Consumption is one atomic `UPDATE`, which makes
  replay impossible. Separation of duties is checked by the policy engine.
- **Unknown outcome.** A timeout after the external write yields `UNKNOWN_OUTCOME`. The sandbox writes in its own
  transaction, so this case is reproducible. Reconciliation is by idempotency key, and tests assert a single write.
- **Embeddings.** Signed feature hashing with SHA-256 (384 dimensions) is the deterministic default. The Azure OpenAI
  adapter requests 384 dimensions to match the column. Both use the same async interface.
- **Migrations.** `0001` creates tables from the ORM metadata so the migration and models match at creation time.
  Later revisions must use explicit operations. This is a known trade-off.
- **Knowledge Base assets.** `scripts/generate_kb_assets.py` reads versions from the lock files and excerpts from the
  source, so the Tools and Explain pages cannot drift from the code.
- **Swagger offline.** Swagger UI loads its assets from the jsDelivr CDN. The nginx policy allows that origin on `/docs`
  only. Air-gapped deployments should serve the assets locally.
- **Redis.** Not added. Rate limiting is in-process and the run registry is in-process. Both are documented limitations.

## Problems found and fixed during the build

- The phone-number redaction pattern matched ISO timestamps in logs. The pattern now requires separators and boundaries.
- Forecast `beds_short` was typed as int but computed as a decimal. The schema now uses float.
- Fault injection never fired because the executor used the registry timeout instead of the configured timeout.
- Approval, denial and execution audit events lacked `incident_id`, so timelines were incomplete.
- Clinician approvers could not read approvals. The Transfers page would have returned 403 for the ed coordinator
  role because `transfers:read` was missing. Both fixed by scope changes in `core/security.py`.
- The Swagger page was blocked by the UI's Content-Security-Policy. Fixed with a `/docs` location policy.
- A repeated run hid the approval step because the previous run had already executed the reassignment. The seeder now
  reruns on API restart to reset the board. Documented in the README.

## Limitations and remaining risks

- Authentication: the demo issuer is the default. OIDC/JWKS validation exists behind `FEATURE_OIDC_JWKS` (off by default), tested with locally generated keys and a mocked JWKS. It has not been run against a real identity provider.
- Authorization: scopes are fixed per role in code. There is no admin interface for role management.
- Data protection: no PostgreSQL row-level security. Tenant isolation is enforced in repositories and tested.
- Audit: the hash chain detects tampering but does not defend against a full rewrite. External anchoring is recommended.
- Operations: runs execute as in-process background tasks. A restart mid-run requires a manual resume. There is no queue.
- Scale: one API worker by default, in-memory rate limiting by default (`FEATURE_SHARED_RATE_LIMIT` adds a Redis store, not run live), one database. One local single-host load run is recorded in `docs/test-report.md`.
- Retention and deletion are not automated.
- Azure: the Bicep template builds (`bicep build`, exit 0) and now creates the Key Vault and managed identities. It has not been deployed and was not validated with `az`.
- The MCP server has no network-level access control in the demo. Production needs private networking and client authentication.
- Clinical safety: the clinical scope guard is keyword-based. It reduces but does not eliminate the risk of clinical
  requests. A clinical safety review is required before any real use.
- No penetration test, SBOM or licence review has been run. Python (`pip-audit`) and frontend (`npm audit --omit=dev`) dependency audits were run in phase 2. Container CVE scans were not run (Trivy not installed; Docker Scout needs a login).

## Phase 2: production hardening (feature flags, guards, verification)

Scope: `prds/projects/PRODUCTION-HARDENING-BRIEF.md`, sections 1 to 6. Not committed. Not pushed. Not deployed.

| Area | Change | Evidence |
|---|---|---|
| Feature flags | `FEATURE_<NAME>` parser, default OFF, strict `true`/`false`, unknown names fail startup. Flags: `OIDC_JWKS`, `AZURE_OPENAI_EMBEDDINGS`, `AZURE_OPENAI_CHAT`, `OTEL_EXPORTER`, `REQUIRE_DB_TLS`, `PUBLIC_DOCS`, `PUBLIC_METRICS`, `SHARED_RATE_LIMIT`. | `backend/app/core/features.py`, `docs/feature-flags.md` |
| Production guards | Refuse dev issuer, `AUTH_MODE=dev` (production requires OIDC), default/short/placeholder secrets, demo seeding, https-less JWKS URL, and any flag that is ON without its configuration. | `backend/app/core/config.py`, live runs in `docs/test-report.md` |
| Exposure | `/docs`, `/redoc`, `/openapi.json` and `/metrics` are off in production unless flagged. | `backend/app/main.py`, `backend/app/api/health.py`, `tests/security/test_production_exposure.py` |
| OIDC/JWKS | RS256 only, key by `kid`, issuer, audience, expiry, leeway, cached JWKS with one refresh on unknown `kid`. Dev-issuer tokens refused while ON. | `backend/app/core/oidc.py`, `tests/unit/test_oidc_jwks.py` |
| Azure adapters | Embeddings and chat selected by flag (legacy provider variables still work when the flag is off). | `backend/app/embeddings/azure_openai.py`, `backend/app/llm/client.py`, `tests/unit/test_flagged_adapters.py` |
| OpenTelemetry | `build_tracer_provider` with OTLP/HTTP exporter (lazy import) or an injected exporter for tests. | `backend/app/core/telemetry.py` |
| Shared rate limit | Store abstraction: in-process (default) or Redis `INCR` (flag). Compose service `redis` in profile `shared-rate-limit`. | `backend/app/core/ratelimit.py`, `docker-compose.yml` |
| Clinical scope | Second, rule-based layer, plus a labelled synthetic set with measured false positives and negatives. Not clinical validation. | `backend/app/core/clinical_guard.py`, `backend/tests/eval/clinical_scope_v1.json`, `test-report.md` |
| Audit race (defect) | Found by the load test: concurrent appends collided on `(tenant_id, seq)` and returned 500. Fixed with a per-tenant transaction advisory lock. | `backend/app/core/audit.py`, `tests/integration/test_audit_concurrency.py` |
| Containers | API and MCP: read-only root, tmpfs `/tmp`, `cap_drop: ALL`, `no-new-privileges`, memory and CPU limits, pids limit. Web: read-only root, limits. Health checks kept. Pip install retries added to the API Dockerfile after a transient index stall. | `docker-compose.yml`, `backend/Dockerfile`, `docker inspect` output in `production-readiness.md` |
| Dependencies | Added `cryptography`, `redis`, `opentelemetry-exporter-otlp-proto-http`. Upgraded `langchain-core` to 1.9.6, `langchain-text-splitters` to 1.2.0, `langgraph` to 1.3.6, `langgraph-checkpoint` to 4.4.2, `langgraph-sdk` to 0.4.17, `pytest` to 9.2.0, `pytest-asyncio` to 1.5.0. `pip-audit` now reports no known vulnerabilities. The lock was regenerated with pip-tools in a Python 3.12 container. | `backend/requirements.in`, `backend/requirements.lock`, `test-report.md` |
| Lint | `ruff check` clean (was 2 C408 findings). | `test-report.md` |
| Azure | Bicep: per-app managed identities, Key Vault (RBAC, purge protection, deny by default with Azure services bypass), secrets referenced by identity, pgvector allow-listed, TLS required, diagnostic placeholders, `listKeys` removed. `bicep build` exit 0. CI workflow added and parses; not run. | `deploy/azure/main.bicep`, `.github/workflows/ci.yml` |
| Load | `scripts/load_test.py` (httpx, asyncio, fixed concurrency). One local single-host run before and after the audit fix. | `test-report.md` |
| Knowledge Base | Tools list regenerated from the lock files (new packages added); readiness text updated. | `scripts/generate_kb_assets.py`, `frontend/src/kb/data.ts` |

Not done in phase 2, with the reason:

- `FEATURE_RLS` (PostgreSQL row-level security). Not implemented. It needs a non-owner application role and the
  `SET LOCAL` tenant hook on every session, including seed and background runs. Tenant isolation remains enforced
  in repositories and tested by the security suite.
- Web container as non-root. The official nginx image runs its master process as root. Switching to an unprivileged
  nginx image is a follow-up.
- Screenshots were not regenerated after the Knowledge Base text changes.
- Image CVE scans (Trivy not installed; Docker Scout needs a login).
- Live tests of Redis, OIDC against a real provider, OTLP against a real collector, and Azure OpenAI calls.

Decisions:

- Production requires OIDC. A production deployment with only a strong JWT secret is refused. One existing unit
  assertion (`test_production_refuses_unsafe_configuration`) was extended to cover this rule; its old form
  expected a strong-secret production configuration to pass without OIDC.
- The feature flags and the audit fix are separate. The audit fix is a correctness fix and is not behind a flag.

