# Architecture

Modular monolith (one API process, one MCP process, one React UI, one PostgreSQL + pgvector database).
No Kafka, no Kubernetes, no per-agent microservices. Extraction criteria are listed at the end.

## Component view

```mermaid
flowchart LR
  subgraph Browser
    UI[React + Vite UI<br/>Knowledge Base, workflows, approvals]
  end
  subgraph Compose stack
    WEB[web: nginx<br/>static UI, /api proxy, /docs]
    API[api: FastAPI<br/>routers, policy, audit, idempotency]
    subgraph Orchestration
      G[LangGraph coordination graph<br/>7 nodes, timeouts, checkpoints]
      AG[Agents, one file each<br/>situation, forecast, flow,<br/>matching, transfer, governance]
      POL[Policy engine<br/>separation of duties, role rules]
    end
    TOOLS[Tool allowlist<br/>read tools, approval-gated mutations]
    ING[Ingestion pipeline<br/>load, chunk, embed, store]
    SBX[Sandbox hospital adapter<br/>in-database, no external system]
    MCP[mcp: FastMCP server<br/>allowlist, guards, minimum necessary]
    PG[(PostgreSQL 16 + pgvector)]
  end
  AZ[(Azure OpenAI<br/>optional embeddings and chat)]
  AI[AI client via MCP]

  UI -->|HTTPS in Azure / HTTP local| WEB --> API
  API --> G --> AG
  G --> POL
  API --> TOOLS --> SBX
  API --> ING
  ING -. optional .-> AZ
  API --> PG
  G --> PG
  SBX --> PG
  AI --> MCP -->|service identity, scopes| API
```

## Sequence: primary workflow with approval gate

```mermaid
sequenceDiagram
  autonumber
  actor C as ED coordinator
  actor B as Bed manager
  actor I as Incident commander
  participant API as API
  participant G as LangGraph graph
  participant DB as PostgreSQL
  participant S as Sandbox adapter
  C->>API: POST /v1/coordination/proposals (202)
  API->>DB: incident + run (CREATED)
  API-->>G: schedule run (background)
  loop 7 nodes
    G->>DB: read control flag (PAUSE/CANCEL?)
    G->>G: agent under timeout
    G->>DB: checkpoint + audit event
  end
  G->>DB: actions PROPOSED, approvals PENDING
  G-->>API: run AWAITING_APPROVAL
  C->>API: GET /v1/coordination/runs/{id} (poll)
  I->>API: POST /v1/approvals (reassign_staff, approve)
  API->>DB: policy check, token hash, action APPROVED
  API-->>I: approval_token (shown once)
  B->>API: POST /v1/approvals (allocate_bed, approve)
  C->>API: POST /v1/actions/{id}/execute (token, Idempotency-Key)
  API->>DB: gates: token, requester, expiry, binding, dependencies
  API->>DB: atomic single-use claim (APPROVED to CONSUMED)
  API->>S: apply with timeout
  alt success
    S->>DB: board change + outbox (idempotency key)
    API->>DB: action SUCCEEDED, audit
  else timeout after write
    S->>DB: write committed
    API->>DB: action UNKNOWN_OUTCOME (never retried)
    C->>API: POST /v1/actions/{id}/reconcile
    API->>DB: found by key, SUCCEEDED
  end
```

## Data model

```mermaid
erDiagram
  HOSPITALS ||--o{ DEPARTMENTS : has
  DEPARTMENTS ||--o{ BEDS : "bed_department_code"
  DEPARTMENTS ||--o{ STAFF_SHIFTS : "roster_department_code"
  ENCOUNTER_REFS }o--|| DEPARTMENTS : "department_code"
  INCIDENTS ||--o{ WORKFLOW_RUNS : opens
  WORKFLOW_RUNS ||--o{ ACTIONS : proposes
  ACTIONS ||--|| APPROVALS : requires
  ACTIONS ||--o{ SANDBOX_OUTBOX : "idempotency_key"
  INCIDENTS ||--o{ AUDIT_EVENTS : "incident_id"
  TRANSFER_DRAFTS }o--|| ENCOUNTER_REFS : "encounter_ref"
  INGESTION_RUNS ||--o{ DOCUMENT_CHUNKS : "run_id, embedding vector(384)"
  BREAK_GLASS_GRANTS }o--|| AUDIT_EVENTS : "recorded as"
  IDEMPOTENCY_KEYS }o--|| ACTIONS : "scope per command"
  HOSPITALS {
    uuid id PK
    string tenant_id
    string code
  }
  BEDS {
    uuid id PK
    string tenant_id
    string code
    string status
    string source
    timestamptz observed_at
    timestamptz ingested_at
  }
  WORKFLOW_RUNS {
    uuid id PK
    string status
    int version
    jsonb input
    jsonb checkpoint
    string control
    string correlation_id
  }
  ACTIONS {
    uuid id PK
    string action_type
    string target
    jsonb params
    string params_hash
    string status
    jsonb outcome
  }
  APPROVALS {
    uuid id PK
    uuid action_id FK
    string status
    string required_role
    string requester_id
    string token_hash
    timestamptz expires_at
    timestamptz consumed_at
  }
  AUDIT_EVENTS {
    uuid id PK
    int seq
    string action
    string prev_hash
    string hash
    jsonb details
  }
  DOCUMENT_CHUNKS {
    uuid id PK
    string source
    bool suspicious
    vector embedding
  }
```

Every table carries `tenant_id`. Repository functions filter on it, so a foreign identifier is indistinguishable from a
missing one (404). Money is not modelled because the domain has no payments. Times are timezone-aware UTC.
Retention and deletion are not automated in this build (see the build log).

## Where each PRD requirement lives

| PRD area | Implementation |
|---|---|
| Six agents, one file each | `backend/app/agents/*.py` |
| Orchestrator with validated transitions | `backend/app/workflows/coordination_graph.py`, `backend/app/domain/state_machine.py` |
| Pause, resume, cancel, timeout | `workflows/service.py`, node wrapper in `coordination_graph.py` |
| Allowlisted tools with schemas and scopes | `backend/app/tools/registry.py`, `mcp_server/registry.py` |
| Approval-gated mutations | `backend/app/workflows/approvals.py`, `workflows/actions.py`, `core/policy.py` |
| Idempotency and unknown outcome | `core/idempotency.py`, `adapters/sandbox_hospital.py`, `tools/mutation_tools.py` |
| Ingestion to pgvector | `backend/app/ingestion/pipeline.py`, migration `0002_pgvector_chunks` |
| Audit and observability | `core/audit.py` (hash chain), `core/telemetry.py` (JSON logs, OTel spans, Prometheus) |
| Privacy and redaction | `core/redaction.py`, `mcp_server/guards.py`, `tools/read_tools.py` |

## Extraction criteria (when a boundary could become a service)

Extract a module only when at least two of these hold: a different scaling profile (for example ingestion throughput),
a different release cadence, a separate data-protection boundary that needs its own network zone, or a team boundary.
Today the MCP server is already a separate process because it is an interoperability boundary with its own identity.
