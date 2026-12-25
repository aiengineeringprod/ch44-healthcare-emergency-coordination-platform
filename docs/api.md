# API reference (REST)

Base URL through the web proxy: `http://localhost:3044/api` (for example `/api/v1/operations/board`).
Direct API: `http://localhost:8044` (for example `/v1/operations/board`). Swagger UI: `/docs` on either port.
OpenAPI document: `/openapi.json`. The in-app **API Reference** page renders the same document.

## Conventions

- **Authentication.** Bearer JWT (HS256 in this demo). Obtain a demo token with `POST /v1/auth/dev-token`.
  The token carries issuer `https://dev-issuer.synthetic.local`, which is refused when `APP_ENV=production`.
- **Authorization.** Scopes come from the role (`backend/app/core/security.py`). Each operation below lists its scope.
  Cross-tenant identifiers return **404**, not 403.
- **Idempotency.** Mutating commands marked *Idempotency-Key required* accept an `Idempotency-Key` header.
  The same key and body return the stored response. The same key with a different body returns **409**.
- **Errors.** RFC 7807 `application/problem+json` with `code` and `correlation_id`. Statuses used: 400, 401, 403, 404,
  409, 422, 429, 500 (generic, no internals), 503 (readiness).
- **Correlation.** Send `X-Correlation-ID` to set one; every response returns `X-Correlation-ID`.
- **Pagination.** List endpoints accept `limit` (1–100) and `offset`, and return `page` metadata.
- **Scope.** Operational only. Requests containing diagnosis, triage, treatment, medication or dosing language are
  refused with **422 `CLINICAL_SCOPE_REFUSED`**.

Example (run from the host with the stack up):

```bash
TOKEN=$(curl -s -X POST localhost:8044/v1/auth/dev-token -H 'content-type: application/json' \
  -d '{"role":"ed_coordinator"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s localhost:8044/v1/operations/board -H "authorization: Bearer $TOKEN"
```

## Operations

### Ops and identity

#### `GET /healthz`
Liveness. No auth. Returns `{"status":"ok"}`.

#### `GET /readyz`
Readiness: database reachable and pgvector installed. **503** `DEPENDENCY_UNAVAILABLE` otherwise.

#### `GET /metrics`
Prometheus text format. Counters: `coord_workflow_runs_total`, `coord_agent_transitions_total`, `coord_approvals_total`,
`coord_tool_failures_total`, `coord_policy_denials_total`, `coord_unknown_outcomes_total`; histogram `coord_http_request_seconds`.
In production (`APP_ENV=production`) this endpoint returns **404** `NOT_FOUND` unless `FEATURE_PUBLIC_METRICS=true`.
The same applies to `/docs`, `/redoc` and `/openapi.json` with `FEATURE_PUBLIC_DOCS`. See [feature-flags.md](feature-flags.md).

#### `POST /v1/auth/dev-token`
Issue a demo token for a role. Body: `{"role": "bed_manager", "tenant_id": "tenant-demo-a", "subject": null}`.
Scope: none. **403** `DEV_ISSUER_DISABLED` when the dev issuer is off. **422** `UNKNOWN_ROLE`.

#### `GET /v1/auth/me`
Returns the principal: `subject`, `tenant_id`, `role`, `scopes`, `issuer`. Scope: bearer only. **401** without a valid token.

### Operations

#### `GET /v1/operations/situation`
Situation Awareness agent output: `summary`, counts, `confidence`, `uncertainty`, `stale_sources`, `conflicts`,
`evidence` (with freshness and provenance). Scope: `operations:read`.

#### `GET /v1/operations/board`
Beds with status and source, bed status counts, encounter flow counts, and encounter references (pseudonymous only).
Scope: `operations:read`.

#### `POST /v1/operations/events`
Ingest an operational event. Body: `event_type` (`ADMISSION_REQUEST`, `DISCHARGE`, `BED_STATUS`, `DIAGNOSTIC_ENQUEUE`,
`TRANSPORT_REQUEST`), `event_time`, `source`, `payload`. Returns **202**. Scope: `coordination:propose`.
Idempotency-Key required. Rate limited (429). Clinical language in `payload` is refused (422).

### Capacity

#### `POST /v1/capacity/forecasts`
Deterministic forecast for `scenario=surge|baseline`. Returns arrival rate, projected demand, usable beds, `beds_short`,
`pressure_index`, `confidence`, `uncertainty`. Scope: `operations:read`. Audited.

### Coordination

#### `POST /v1/coordination/proposals`
Start a coordination run. Body: `incident_title`, `scenario`, optional `transfer` (encounter ref, destination code,
three readiness flags), optional `operator_notes`. Returns **202** with `run_id`, `incident_id`, `status`, `links.run`.
The graph runs in the background and stops at `AWAITING_APPROVAL` when proposals exist.
Scope: `coordination:propose`. Rate limited. Clinical language is refused (422 `CLINICAL_SCOPE_REFUSED`).

#### `GET /v1/coordination/runs`
Paginated run list (`items`, `page`). Scope: `operations:read`.

#### `GET /v1/coordination/runs/{run_id}`
Run state: `status`, `completed_nodes`, `outputs` (typed agent outputs), `actions` (with state), `approvals` (never the token).
**404** for unknown or other-tenant runs. Scope: `operations:read`.

#### `POST /v1/coordination/runs/{run_id}/pause`
Request a pause at the next node boundary. Allowed from `CREATED` or `RUNNING`. Body: `{"reason": "..."}`.
Scope: `coordination:propose`. **409** `INVALID_STATE` otherwise.

#### `POST /v1/coordination/runs/{run_id}/resume`
Resume a `PAUSED` or `TIMED_OUT` run from its checkpoint. Returns **202**. Completed nodes are not re-run.
Scope: `coordination:propose`. **409** `INVALID_STATE` otherwise.

#### `POST /v1/coordination/runs/{run_id}/cancel`
Cancel a run. Open proposals become `CANCELLED`. Scope: `coordination:propose`. **409** when already terminal.

### Resources and transfers

#### `GET /v1/resources/availability`
Beds by department and status, staff on shift with shortfall, transport and diagnostic slots, diagnostic queues.
Scope: `resources:read`.

#### `POST /v1/transfers/drafts`
Create a transfer draft and run the transfer checklist. Body: `encounter_ref` (pattern `PT-SYN-\d{4,}`),
`destination_facility_code`, three readiness flags. Returns **201** with `status` (`DRAFT` or `READY_FOR_APPROVAL`),
`completeness` and the checklist. Submission is not part of this call. Scope: `transfers:draft`.
Idempotency-Key required. **404** unknown encounter. Clinical language is refused.

#### `GET /v1/transfers/drafts`
Paginated drafts. Scope: `transfers:read`.

### Approvals and actions

#### `GET /v1/approvals`
Paginated approvals with action details. Filter with `status` (`PENDING`, `APPROVED`, `REJECTED`, `CONSUMED`, `EXPIRED`).
Scope: `approvals:read`.

#### `POST /v1/approvals`
Approve or reject a proposed action. Body: `approval_id`, `decision` (`approve`|`reject`), `reason`.
On approval the response includes `approval_token`, shown once. It is bound to the action, the requester, the
parameter hash and the expiry, and it is single use.
Scope: `approvals:decide`. Policy: the approver's role must match the required role (incident commanders may approve
resource actions). Requesters cannot approve their own actions. **403** `POLICY_DENIED`; **409** `APPROVAL_NOT_PENDING` or `APPROVAL_EXPIRED`.

#### `GET /v1/actions/{action_id}`
Action state: `status`, `params`, `outcome`. Scope: `operations:read`.

#### `POST /v1/actions/{action_id}/execute`
Execute an approved action. Body: `{"approval_token": "..."}`. Gates: token match, requester binding, expiry,
parameter hash, dependencies `_depends_on` succeeded, then an atomic single-use claim. A timeout returns
`status: UNKNOWN_OUTCOME` and is not retried. Scope: `actions:execute`. Idempotency-Key required.
Errors: **403** `APPROVAL_TOKEN_INVALID` or `POLICY_DENIED`; **409** `APPROVAL_NOT_USABLE` (replay),
`APPROVAL_BINDING_MISMATCH`, `DEPENDENCY_NOT_SATISFIED`, `APPROVAL_EXPIRED`.

#### `POST /v1/actions/{action_id}/reconcile`
Resolve an `UNKNOWN_OUTCOME` action by checking the external system by idempotency key. Result is `SUCCEEDED` or `FAILED`.
Scope: `actions:execute`. **409** `NOT_RECONCILABLE` for any other state.

### Incidents, audit and access

#### `GET /v1/incidents`
Paginated incidents. Scope: `incidents:read`.

#### `GET /v1/incidents/{incident_id}/timeline`
Audit events for the incident in order, with `chain_valid`. Scope: `incidents:read`.

#### `GET /v1/audit/events`
Paginated audit events, newest first. Scope: `audit:read`.

#### `GET /v1/audit/export`
Full export with `chain_valid`. Query `format=json|csv`. CSV responses carry `X-Chain-Valid`. Details are redacted.
Scope: `audit:read`.

#### `POST /v1/access/break-glass`
Request time-limited encounter access. Body: `reason` (20–300 characters), `minutes` (1–30). Returns **201** with
`grant_id` and `expires_at`. Always audited. Grants no approval or write rights. Scope: `incidents:read`.

#### `GET /v1/encounters/{ref}`
Minimum-necessary encounter view: `ref`, `department_code`, `bed_class`, `flow_status`, `wait_minutes` only.
Requires `encounters:read` or an active break-glass grant. **403** `BREAK_GLASS_REQUIRED` otherwise. Every view is audited.
Scope: `incidents:read` plus the break-glass condition.

### Ingestion and knowledge

#### `POST /v1/ingestion/runs`
Run the `synthetic-docs` pipeline: load, chunk, embed, store in pgvector. Replaces the tenant's chunks.
Body: `{"source_set": "synthetic-docs"}`. Returns **201** with counts and flagged chunks. Scope: `ingestion:write`.

#### `GET /v1/ingestion/runs`
Recent ingestion runs. Scope: `ingestion:read`.

#### `GET /v1/knowledge/search`
Semantic search with `q` (2–200 characters) and `k` (1–10). Results carry `suspicious` flags and `untrusted_content`
wrapped in delimiters. Clinical queries are refused (422). Scope: `knowledge:read`.

### Tools

#### `GET /v1/tools`
The allowlisted tool catalogue: input schema, output fields, required scopes, side-effect class, timeout, idempotency and
approval requirement. Scope: `knowledge:read`.
