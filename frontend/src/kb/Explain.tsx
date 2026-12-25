import { useState } from "react";
import codeExcerpts from "../generated/codeExcerpts.json";

interface Excerpt { id: string; title: string; path: string; explanation: string; code: string }

const FOLDERS = `healthcare-emergency-coordination-platform/
  backend/app/
    core/        config, security (JWT, scopes), policy (isolated engine), redaction, audit chain, telemetry
    domain/      Pydantic schemas, operational data, state machines
    db/          SQLAlchemy models, tenant-scoped repositories, seeder
    agents/      one file per agent
    tools/       allowlisted tool registry, read tools, approval-gated mutation tools
    workflows/   LangGraph orchestrator, run lifecycle, approvals, actions
    ingestion/   load -> chunk -> embed -> pgvector; synthetic corpus
    adapters/    sandbox hospital adapter (no external system)
    llm/ embeddings/   provider-neutral interfaces, deterministic defaults, Azure OpenAI adapters
    api/         one router per resource
  backend/tests/ unit, integration, contract, security, failure, eval, e2e
  mcp_server/    FastMCP server, one file per tool group, allowlist registry, guards
  frontend/      React + Vite + TypeScript UI (this app)
  deploy/azure/  Bicep for Container Apps, PostgreSQL flexible server (pgvector), Azure OpenAI`;

const FLOW = [
  "1. The browser calls /api/v1/... through nginx. The API validates the bearer token and scopes.",
  "2. POST /v1/coordination/proposals validates the input, rejects clinical language, creates an incident and a run, then schedules the LangGraph graph.",
  "3. Each graph node reads the control flag (pause or cancel), runs one agent under a timeout, and writes a checkpoint and an audit event.",
  "4. propose_actions writes Action and Approval rows. Nothing executes here.",
  "5. An authorised approver decides. The API returns a single-use token once.",
  "6. The requester executes with the token. The executor checks the token, expiry, parameter hash, dependencies and policy, then calls the sandbox adapter with a timeout.",
  "7. A timeout becomes UNKNOWN_OUTCOME. Reconciliation resolves it by idempotency key. Every step is in the hash-chained audit trail.",
];

export default function Explain() {
  const excerpts = codeExcerpts.excerpts as Excerpt[];
  const [active, setActive] = useState(excerpts[0].id);
  const current = excerpts.find((e) => e.id === active) ?? excerpts[0];
  return (
    <section>
      <h1>Explain the Code</h1>
      <p className="muted">A guided tour. Code blocks are real excerpts read from the repository when the knowledge assets were generated.</p>
      <div className="card">
        <h2>Folder map</h2>
        <pre className="code">{FOLDERS}</pre>
      </div>
      <div className="card" style={{ marginTop: "1rem" }}>
        <h2>Request flow</h2>
        <ol>{FLOW.map((f) => <li key={f} style={{ marginBottom: 4 }}>{f.replace(/^\d\.\s/, "")}</li>)}</ol>
      </div>
      <div className="tabs" role="tablist" aria-label="Code sections" style={{ marginTop: "1rem" }}>
        {excerpts.map((e) => (
          <button key={e.id} role="tab" aria-selected={active === e.id} className={`tab ${active === e.id ? "active" : ""}`} onClick={() => setActive(e.id)}>
            {e.title}
          </button>
        ))}
      </div>
      <div className="card" key={current.id} style={{ animation: "fadeIn 300ms ease both" }}>
        <h2>{current.title}</h2>
        <p className="muted"><code>{current.path}</code></p>
        <p>{current.explanation}</p>
        <pre className="code" data-testid="code-excerpt">{current.code}</pre>
      </div>
    </section>
  );
}
