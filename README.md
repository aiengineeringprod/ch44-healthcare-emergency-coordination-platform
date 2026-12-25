# Healthcare Emergency Coordination Platform

Companion project for **Chapter 44** of *Mastering Agentic AI Engineering*: coordinating emergency department capacity,
patient flow, staffing, diagnostics and transfer logistics with bounded agents, explicit human decision rights and an
auditable trail.

> **Scope and safety.** This is an **operational coordination** tool. It does **not** diagnose, assign triage priority,
> or recommend treatment. Clinician authority remains outside the system. All patients, staff, facilities, feeds and
> documents are **synthetic**. No real EHR, bed-management, device, transport or payment system is contacted.
> It is **not production ready** (see [Limitations](#limitations-and-what-is-not-verified)).

## Quickstart (Docker Compose)

Requirements: Docker Desktop (or Docker Engine) with Compose v2. Nothing else needs to be installed on the host.

```bash
cp .env.example .env          # optional: local overrides; the defaults work for a demo
docker compose up -d --build  # builds api, mcp and web; starts postgres (pgvector)
docker compose ps             # wait until all four services show (healthy)
```

| Service | URL on the host | Purpose |
|---|---|---|
| Web UI | http://localhost:3044 | React application with the Knowledge Base |
| Swagger UI | http://localhost:3044/docs (or http://localhost:8044/docs) | Interactive API documentation |
| API | http://localhost:8044 | FastAPI service (`/readyz`, `/healthz`, `/metrics`) |
| MCP server | http://localhost:9044/mcp | Model Context Protocol endpoint (`/healthz` for probes) |
| PostgreSQL | localhost:5544 | PostgreSQL 16 with pgvector (`coord` database) |

The API applies Alembic migrations on start and refreshes the synthetic demo board. Open the UI, choose a demo role in
the sidebar, and start a run from **Coordination**.

Stop and reset:

```bash
docker compose down            # stop, keep data
docker compose down -v         # stop and delete the database volume
```

### Configuration

Copy `.env.example` to `.env` (never commit `.env`). Relevant variables:

| Variable | Default | Notes |
|---|---|---|
| `APP_ENV` | `development` | `production` refuses the demo issuer, the default JWT secret and demo seeding |
| `JWT_SECRET` | local demo value | Must be 32+ characters in production |
| `DEV_ISSUER_ENABLED` | `true` | Demo tokens for each role. Refused when `APP_ENV=production` |
| `SANDBOX_FAULT_MODE` | `none` | `timeout_after_write` or `timeout_before_write` to demonstrate unknown outcomes |
| `EMBEDDING_PROVIDER` | `hashing` | Deterministic local embedder. `azure_openai` uses the optional Azure adapter |
| `LLM_PROVIDER` | `fake` | Deterministic fake. `azure_openai` is optional and never required |
| `AZURE_OPENAI_*` | empty | Endpoint, key (from Key Vault or a secret store), deployment names |
| `POSTGRES_PASSWORD` | local demo value | Change for any shared environment |
| `WEB_PORT`, `API_PORT`, `MCP_PORT`, `PG_PORT` | 3044, 8044, 9044, 5544 | Port overrides |

### Feature flags

Every disabled or simulated capability is an explicit flag named `FEATURE_<NAME>`. All default to `false`. Accepted
values are `true` and `false`; anything else fails startup, and so does an unknown `FEATURE_*` name. Each flag lists
its default, what it enables, what it requires, and what is still unverified when it is on in
[docs/feature-flags.md](docs/feature-flags.md).

| Flag | Enables (when `true`) | Requires |
|---|---|---|
| `FEATURE_OIDC_JWKS` | RS256 token validation against a JWKS URL (issuer, audience, expiry, `kid`) | `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` |
| `FEATURE_AZURE_OPENAI_EMBEDDINGS` | Azure OpenAI embeddings for ingestion and search | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` |
| `FEATURE_AZURE_OPENAI_CHAT` | Azure OpenAI chat behind the LLM interface (text only) | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` |
| `FEATURE_OTEL_EXPORTER` | OTLP/HTTP span export | `OTEL_EXPORTER_OTLP_ENDPOINT` |
| `FEATURE_REQUIRE_DB_TLS` | Startup refused unless `DATABASE_URL` requests TLS | TLS in `DATABASE_URL` |
| `FEATURE_PUBLIC_DOCS` | Keeps `/docs` and `/openapi.json` on in production | none |
| `FEATURE_PUBLIC_METRICS` | Keeps `/metrics` on in production | none |
| `FEATURE_SHARED_RATE_LIMIT` | Redis-backed rate limit shared across replicas | `REDIS_URL` and the `shared-rate-limit` Compose profile |

Production (`APP_ENV=production`) refuses to start with the demo issuer, a default or short JWT secret, demo seeding,
or without `FEATURE_OIDC_JWKS`. To run the optional Redis service:

```bash
docker compose --profile shared-rate-limit up -d redis
```

Production readiness, with every item marked Done, Flagged OFF or Not verifiable here, is in
[docs/production-readiness.md](docs/production-readiness.md).

## Screenshots of the running application

Captured from the running Compose stack by `scripts/capture_screenshots.py` (Playwright, Chromium).

**Operations**

- [Dashboard](docs/screenshots/01-dashboard.png): live board, KPIs, flow infographic, situation summary.
- [Coordination run in progress](docs/screenshots/02-primary-workflow-run.png): seven-step LangGraph progress and agent outputs.
- [Approval gate](docs/screenshots/03-approval-gate.png): proposed actions, dependencies and the role each needs.
- [Approval token issued](docs/screenshots/04-approval-token-issued.png): single-use token shown once to the approver.
- [Execution succeeded](docs/screenshots/05-execution-succeeded.png): dependency-ordered execution in the sandbox.
- [Approvals queue](docs/screenshots/06-approvals-queue.png): role-based decisions and states.
- [Resources](docs/screenshots/07-resources.png): beds by department, staff against minimums, queues.
- [Transfer checklist](docs/screenshots/08-transfer-checklist.png): operational readiness; clinician approval stays open.
- [Audit trail](docs/screenshots/09-audit-trail.png): hash-chained events with chain verification.
- [Ingestion and knowledge search](docs/screenshots/10-ingestion-knowledge-search.png): pgvector search; untrusted text flagged.

**Knowledge Base**

- [Term glossary](docs/screenshots/11-kb-term-glossary.png)
- [About this Project](docs/screenshots/12-kb-about-this-project.png)
- [Tools & Frameworks](docs/screenshots/13-kb-tools-and-frameworks.png)
- [Explain the Code](docs/screenshots/14-kb-explain-the-code.png)
- [API Reference](docs/screenshots/15-kb-api-reference.png)
- [Check My Understanding](docs/screenshots/16-kb-check-my-understanding.png)
- [Swagger UI](docs/screenshots/17-swagger-ui.png)

To regenerate them against a fresh stack:

```bash
docker compose restart api     # reseeds the synthetic board
pip install -r scripts/requirements-screenshots.txt && playwright install chromium
python3 scripts/capture_screenshots.py --base http://localhost:3044
```

## How the coordination works

1. `POST /v1/coordination/proposals` creates an incident and a run, then the LangGraph orchestrator runs seven nodes:
   situation awareness, capacity forecast, patient flow, resource matching, transfer checklist, proposals, governance.
2. Agents only propose. Each output is a versioned Pydantic model with evidence, freshness, confidence, uncertainty
   and provenance. Stale or conflicting records are flagged and excluded from matching.
3. Each consequential action needs a human decision by the required role (bed manager, incident commander or clinician
   approver). Requesters cannot approve their own actions. Approval returns a single-use token bound to the action,
   requester, parameter hash and expiry.
4. Execution checks every gate, then calls the sandbox adapter under a timeout. A timeout is an **unknown outcome**:
   it is never retried blindly. Reconciliation checks the external record by idempotency key.
5. Every step is written to a hash-chained audit trail. Runs can be paused, resumed (from the PostgreSQL checkpoint) or
   cancelled.

Architecture, sequence and data-model diagrams (Mermaid) are in [docs/architecture.md](docs/architecture.md).

## API documentation

- Every endpoint, with scope, idempotency rules, errors and examples: [docs/api.md](docs/api.md).
- Live OpenAPI: `GET /openapi.json`. Interactive: `/docs`. In the UI: **Knowledge Base > API Reference**.
- Authenticate with `POST /v1/auth/dev-token` (demo issuer), then `Authorization: Bearer <token>`.

```bash
TOKEN=$(curl -s -X POST localhost:8044/v1/auth/dev-token -H 'content-type: application/json' \
  -d '{"role":"ed_coordinator"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s localhost:8044/v1/operations/situation -H "authorization: Bearer $TOKEN"
```

## Tests

All test commands run inside the Compose stack, against the real PostgreSQL + pgvector service. The stack must be up.

```bash
docker compose run --rm api pytest                 # backend: unit, integration, contract, security, failure, eval, e2e
docker compose run --rm mcp pytest                 # MCP server: contract, guards, integration with the API
cd frontend && npm ci && npm test                  # UI: navigation contract, quiz, badges, KB content
docker compose run --rm api ruff check app tests   # lint (must be clean)
cd frontend && npm audit --omit=dev                # production dependency audit
python3 scripts/load_test.py --base http://localhost:8044   # local single-host load measurement
```

Exact counts and the commands actually run are recorded in [docs/test-report.md](docs/test-report.md).
Test layers: `backend/tests/unit`, `integration`, `contract` (OpenAPI snapshot and docs coverage), `security`
(tenancy, authorization, separation of duties, token binding, injection, redaction, rate limits), `failure`
(timeouts, unknown outcomes, duplicate delivery, database outage), `eval` (versioned golden dataset with metrics),
`e2e` (primary surge path and three failure paths).

## Repository layout

```text
backend/            FastAPI app, agents (one file each), LangGraph orchestrator, tools, ingestion, Alembic, tests
mcp_server/         MCP server (FastMCP): allowlist registry, guards, one file per tool group, tests
frontend/           React + Vite + TypeScript UI, Recharts, React Router, Vitest tests, nginx.conf
db/init/            Idempotent pgvector extension bootstrap
deploy/azure/       Bicep: Container Apps, PostgreSQL Flexible Server with pgvector, Azure OpenAI embeddings
scripts/            Screenshot capture (Playwright) and Knowledge Base asset generator
docs/               Architecture, API, threat model, test report, build log, screenshots
docker-compose.yml  postgres (pgvector), api, mcp, web, each with health checks
```

## Security boundaries

- Synthetic data only. Encounter references are pseudonymous and carry no names, identifiers, diagnoses or notes.
- Least-privilege roles (scopes derived from roles in code). Tenant filter on every repository query (cross-tenant returns 404).
- Break-glass: reason of 20+ characters, time limit of 30 minutes or less, audited, no approval or write rights.
- Policy enforced in code and in the MCP server, not in prompts. The LLM and retrieved text cannot approve or execute.
- Prompt-injection flags on ingested text, untrusted-content delimiters, and tests for both.
- Logs, audit details and exports are redacted for personal, health, financial and credential patterns.
- Threat model (STRIDE) with a control and a test for each row: [docs/threat-model.md](docs/threat-model.md).

## Azure

`deploy/azure/main.bicep` defines a Log Analytics workspace, a Container Apps environment (API and MCP internal, web
external), a Key Vault (RBAC, purge protection) with secrets referenced by per-app managed identities, a PostgreSQL
Flexible Server with `azure.extensions = VECTOR` and TLS required, and an Azure OpenAI account with a
`text-embedding-3-small` deployment requested at 384 dimensions. The CI workflow in `.github/workflows/ci.yml` runs
the same commands as [docs/test-report.md](docs/test-report.md); it has not been run.

```bash
bicep build deploy/azure/main.bicep           # or: az bicep build --file deploy/azure/main.bicep
```

The template builds without errors. **It has not been deployed**, and no Azure resources were created. Before any
deployment, supply container images, secrets from Key Vault, and a production authentication design (see limitations).

## Limitations and what is not verified

- **Not production ready.** Local tests do not establish production readiness.
- Demo authentication uses a labelled dev issuer with an HS256 secret. Production needs OIDC/JWKS validation, which is
  not implemented.
- Rate limiting and the MCP token cache are in-process. Several replicas need a shared store.
- Background runs use in-process tasks. A restart during a run leaves it resumable from its checkpoint, not automatically resumed.
- The sandbox adapter is an in-database simulation. Real hospital integration is out of scope.
- Azure deployment, Azure OpenAI calls, penetration testing, and clinical or privacy review were **not** performed.
  Load testing was run once on one local host only ([docs/test-report.md](docs/test-report.md)).
- Row-level security (`FEATURE_RLS`) is not implemented. Tenant isolation is enforced in repositories and tested.
- The web container runs nginx as root (official image). Container CVE scans were not run.
- The full list, with status for each item, is in [docs/production-readiness.md](docs/production-readiness.md).
- Retention and deletion automation is not implemented; the data model supports it through timestamps and tenant scoping.

Build phases, decisions and remaining risks: [docs/build-log.md](docs/build-log.md).
