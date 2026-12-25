#!/usr/bin/env python3
"""Generates the Knowledge Base assets that the UI shows:

  frontend/src/generated/toolVersions.json  versions read from backend/requirements.lock and frontend/package-lock.json
  frontend/src/generated/codeExcerpts.json   real excerpts read from the repository source files

Run on the host after changing code or lock files:  python3 scripts/generate_kb_assets.py
Nothing here calls the network. Output is deterministic.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "src" / "generated"


def lock_versions(path: Path) -> dict[str, str]:
    versions: dict[str, str] = {}
    for line in path.read_text().splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-\[\]]+)==([^\s#]+)", line.strip())
        if m:
            versions[m.group(1).split("[")[0].lower().replace("_", "-")] = m.group(2)
    return versions


def npm_versions(path: Path) -> dict[str, str]:
    data = json.loads(path.read_text())
    packages = data.get("packages", {})
    out: dict[str, str] = {}
    for key, meta in packages.items():
        if key.startswith("node_modules/") and key.count("node_modules/") == 1:
            out[key.removeprefix("node_modules/")] = meta.get("version", "")
    return out


TOOLS = [
    # (name, source, lock key, layer, role, why)
    ("Python", "backend/Dockerfile", None, "Runtime", "Application language", "Typed async services; python:3.12-slim base image."),
    ("FastAPI", "backend/requirements.lock", "fastapi", "Backend", "HTTP API, OpenAPI and Swagger UI", "Typed routes produce the contract that the UI and tests use."),
    ("Pydantic", "backend/requirements.lock", "pydantic", "Backend", "Request, response and agent output schemas", "Versioned schemas with extra='forbid' on agent contracts."),
    ("pydantic-settings", "backend/requirements.lock", "pydantic-settings", "Backend", "Environment configuration", "Secrets come from the environment only."),
    ("SQLAlchemy", "backend/requirements.lock", "sqlalchemy", "Backend", "Async ORM and tenant-scoped queries", "Repository boundary enforces tenant_id on every query."),
    ("asyncpg", "backend/requirements.lock", "asyncpg", "Backend", "Async PostgreSQL driver", "Used by the running API."),
    ("psycopg", "backend/requirements.lock", "psycopg", "Backend", "Sync driver for Alembic migrations", "Alembic env derives a psycopg URL from DATABASE_URL."),
    ("Alembic", "backend/requirements.lock", "alembic", "Backend", "Schema migrations", "No create_all at runtime; migrations are the only schema path."),
    ("PyJWT", "backend/requirements.lock", "pyjwt", "Security", "JWT validation (HS256 demo issuer; RS256 via JWKS behind FEATURE_OIDC_JWKS)", "Audience, issuer, expiry and algorithm allowlist are validated; dev issuer refused in production."),
    ("cryptography", "backend/requirements.lock", "cryptography", "Security", "RSA key support for RS256 JWKS validation", "Only used when FEATURE_OIDC_JWKS is on; tests use locally generated keys."),
    ("Redis client (redis-py)", "backend/requirements.lock", "redis", "Operations", "Shared rate-limit store behind FEATURE_SHARED_RATE_LIMIT", "PostgreSQL stays the source of truth; Redis is used only when its flag is on."),
    ("LangGraph", "backend/requirements.lock", "langgraph", "Agentic", "Orchestrator state graph", "Seven nodes with timeouts, pause/cancel checks and checkpoints."),
    ("LangChain Core", "backend/requirements.lock", "langchain-core", "Agentic", "Document model for ingestion", "Standard Document type with source metadata."),
    ("LangChain Text Splitters", "backend/requirements.lock", "langchain-text-splitters", "Agentic", "Recursive chunking for ingestion", "Chunks keep source and index metadata."),
    ("MCP Python SDK (FastMCP)", "mcp_server/requirements.lock", "mcp", "Agentic", "Model Context Protocol server over streamable HTTP", "Official SDK; allowlisted tools with schemas."),
    ("httpx", "backend/requirements.lock", "httpx", "Backend", "Outbound HTTP (Azure adapters, MCP calls)", "MockTransport makes adapters testable offline."),
    ("OpenTelemetry API and SDK", "backend/requirements.lock", "opentelemetry-sdk", "Observability", "Spans around graph nodes and tool calls", "Exporter off by default; FEATURE_OTEL_EXPORTER installs a tracer provider."),
    ("OpenTelemetry OTLP/HTTP exporter", "backend/requirements.lock", "opentelemetry-exporter-otlp-proto-http", "Observability", "Sends spans to OTEL_EXPORTER_OTLP_ENDPOINT when the flag is on", "Imported lazily, so the flag-off path needs no exporter."),
    ("prometheus-client", "backend/requirements.lock", "prometheus-client", "Observability", "Counters and histograms at /metrics", "Approvals, denials, unknown outcomes, node transitions."),
    ("pytest", "backend/requirements.lock", "pytest", "Testing", "Test runner for all backend and MCP suites", "Markers separate integration, security, failure, eval and e2e."),
    ("pytest-asyncio", "backend/requirements.lock", "pytest-asyncio", "Testing", "Async test support", "Runs API tests with ASGI transport."),
    ("ruff", "backend/requirements.lock", "ruff", "Testing", "Linting", "Run as a quality gate on the backend."),
    ("PostgreSQL", "docker-compose.yml", None, "Data", "Source of truth for all durable state", "Image pgvector/pgvector:pg16 provides PostgreSQL 16 with pgvector."),
    ("pgvector", "docker-compose.yml", None, "Data", "Vector similarity for ingestion and search", "HNSW index on cosine distance over 384-dimension embeddings."),
    ("React", "frontend/package-lock.json", "react", "Frontend", "Single-page UI", "Hooks and Suspense-free data loading keep state explicit."),
    ("react-dom", "frontend/package-lock.json", "react-dom", "Frontend", "DOM renderer", "Paired with React."),
    ("React Router", "frontend/package-lock.json", "react-router-dom", "Frontend", "Client routes and Knowledge Base pages", "Nested menu routes are declared in App.tsx."),
    ("Recharts", "frontend/package-lock.json", "recharts", "Frontend", "Bar charts for beds, staff and queues", "Animated bars; responsive containers."),
    ("Vite", "frontend/package-lock.json", "vite", "Frontend", "Dev server and production build", "Proxies /api to the API during development."),
    ("TypeScript", "frontend/package-lock.json", "typescript", "Frontend", "Static typing for the UI", "Strict mode with noUnusedLocals."),
    ("Vitest", "frontend/package-lock.json", "vitest", "Testing", "Component tests for menus, quiz and badges", "Runs in jsdom."),
    ("Testing Library", "frontend/package-lock.json", "@testing-library/react", "Testing", "User-centred component tests", "Queries by role and label."),
    ("nginx", "frontend/Dockerfile", None, "Infrastructure", "Serves the UI and proxies /api, /docs and /openapi.json", "Non-root friendly static serving with health endpoint."),
    ("Docker Compose", "docker-compose.yml", None, "Infrastructure", "Local stack with health checks", "postgres, api, mcp and web; ports 5544, 8044, 9044 and 3044."),
    ("Playwright (Chromium)", "scripts/requirements-screenshots.txt", "playwright", "Testing", "Captures screenshots from the running app", "Drives the working stack; no mocked pages."),
    ("Azure Container Apps", "deploy/azure/main.bicep", None, "Azure", "Hosts api, mcp and web containers", "Bicep template; not deployed by this project."),
    ("Azure Database for PostgreSQL", "deploy/azure/main.bicep", None, "Azure", "Managed PostgreSQL flexible server with pgvector allow-listed", "Extension configured through server configuration."),
    ("Azure OpenAI", "deploy/azure/main.bicep", None, "Azure", "Optional embeddings (text-embedding-3-small) and chat", "Adapters are optional; deterministic defaults are used in tests."),
]


def build_tools() -> dict:
    py = lock_versions(ROOT / "backend" / "requirements.lock")
    mcp_lock = ROOT / "mcp_server" / "requirements.lock"
    mcp_versions = lock_versions(mcp_lock) if mcp_lock.exists() else {}
    npm = npm_versions(ROOT / "frontend" / "package-lock.json")
    pw = lock_versions(ROOT / "scripts" / "requirements-screenshots.txt") if (ROOT / "scripts" / "requirements-screenshots.txt").exists() else {}
    fixed = {
        "Python": "3.12", "PostgreSQL": "16", "pgvector": "0.8 (pgvector/pgvector:pg16)",
        "Docker Compose": "v2 (compose file version 'name' key)", "nginx": "1.27 (nginx:alpine image)",
        "Azure Container Apps": "Bicep API 2024-03-01", "Azure Database for PostgreSQL": "Flexible Server 2023-12-01-preview",
        "Azure OpenAI": "2024-10-21 API version",
    }
    tools = []
    for name, source, key, layer, role, why in TOOLS:
        if key is None:
            version = fixed.get(name, "")
        elif source.startswith("mcp_server"):
            version = mcp_versions.get(key.replace("_", "-"), "")
        elif source.startswith("scripts"):
            version = pw.get(key.replace("_", "-"), "")
        elif source.startswith("frontend"):
            version = npm.get(key, "")
        else:
            version = py.get(key.replace("_", "-"), "")
        tools.append({"name": name, "version": version or "see lock file", "layer": layer, "role": role, "why": why, "source": source})
    return {"generatedFrom": ["backend/requirements.lock", "mcp_server/requirements.lock", "frontend/package-lock.json"],
            "tools": tools}


EXCERPTS = [
    ("graph", "Orchestrator graph", "backend/app/workflows/coordination_graph.py", "def build_graph",
     "Builds the LangGraph state graph in a fixed order. Each node is wrapped so it checks pause and cancel flags, runs under a timeout and writes a checkpoint.", 26),
    ("node", "Node wrapper (pause, timeout, checkpoint)", "backend/app/workflows/coordination_graph.py", "def _wrap",
     "This wrapper is what makes the orchestrator pausable and resumable. PAUSE and CANCEL raise before a node runs. The timeout maps to TIMED_OUT.", 30),
    ("situation", "Situation Awareness agent", "backend/app/agents/situation_awareness.py", "async def run",
     "Summarises counts from approved feeds, flags stale sources and conflicting bed records, and sends only delimited facts to the LLM client.", 30),
    ("forecast", "Capacity Forecast agent", "backend/app/agents/capacity_forecast.py", "async def run",
     "A transparent estimate: hourly arrival rate times a 2-hour horizon times the scenario multiplier, compared with usable beds.", 30),
    ("flow", "Patient Flow agent", "backend/app/agents/patient_flow.py", "async def run",
     "Operational thresholds only. Finds cleaning backlog, diagnostic delay, transfer waits and staffing shortfalls, and records dependencies between them.", 30),
    ("matching", "Resource Matching agent", "backend/app/agents/resource_matching.py", "async def run",
     "Hard constraints: class match, fresh and non-conflicting beds, and RN minimums, possibly met by a planned reassignment. Queue order is by waiting time, not clinical priority.", 40),
    ("transfer", "Transfer Coordination agent", "backend/app/agents/transfer_coordination.py", "async def run",
     "Checks operational items only. Clinician approval is always recorded as open, and the agent cannot approve.", 32),
    ("governance", "Governance & Audit agent", "backend/app/agents/governance_audit.py", "async def run",
     "Verifies that actions require approval, that stale data is disclosed, that agent text contains no clinical recommendation, and that events were recorded.", 36),
    ("policy", "Policy engine", "backend/app/core/policy.py", "class BuiltinPolicyEngine",
     "Decides who may approve which action. It enforces separation of duties and the clinician-only rule for transfers. The interface can be replaced by an OPA adapter.", 34),
    ("approvals", "Approval decision", "backend/app/workflows/approvals.py", "async def decide",
     "Checks status, expiry, policy and separation of duties before issuing the token. Only the hash of the token is stored.", 40),
    ("actions", "Execution gates", "backend/app/workflows/actions.py", "async def execute",
     "Token match, requester binding, expiry, parameter hash, dependency checks, then an atomic single-use claim before the external call.", 40),
    ("mutation", "Approval-gated mutation tools", "backend/app/tools/mutation_tools.py", "async def invoke_mutation",
     "Maps an approved action to its registered tool, validates parameters, and calls the adapter under a timeout. A timeout raises UnknownOutcome, never a retry.", 28),
    ("registry", "Tool allowlist", "backend/app/tools/registry.py", "TOOL_REGISTRY",
     "Every tool declares its input model, scopes, side-effect class, timeout, idempotency and approval requirement. Anything unlisted is forbidden.", 22),
    ("audit", "Hash-chained audit", "backend/app/core/audit.py", "async def record_audit",
     "Each event stores the previous hash. Details are redacted before hashing. verify_chain() detects any tampering.", 36),
    ("redaction", "Redaction", "backend/app/core/redaction.py", "SENSITIVE_KEY_PARTS",
     "Key-based and pattern-based redaction for logs, audit details and exports, plus a minimum-necessary projection.", 26),
    ("ingestion", "Ingestion pipeline", "backend/app/ingestion/pipeline.py", "def detect_injection",
     "Flags instruction-like text in documents. Search results are returned inside untrusted delimiters, and clinical queries are refused.", 30),
    ("sandbox", "Sandbox hospital adapter", "backend/app/adapters/sandbox_hospital.py", "async def apply",
     "The only external-style system in the demo, held in the database. Fault modes reproduce timeouts before or after the write, so reconciliation can be tested.", 34),
    ("mcp-guards", "MCP guards", "mcp_server/guards.py", "def project",
     "Minimum-necessary projection for MCP outputs, token-shape checks and scope checks, enforced in the server rather than in prompts.", 30),
    ("mcp-mutation", "MCP mutation tool", "mcp_server/tools/mutation_tools.py", "def execute_approved_action",
     "Requires a token. A timeout returns UNKNOWN_OUTCOME and is never retried by the server.", 26),
]


def excerpt(rel: str, anchor: str, lines: int) -> str:
    text = (ROOT / rel).read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(text):
        if anchor in line:
            return "\n".join(text[i:i + lines]).rstrip()
    raise SystemExit(f"anchor not found: {anchor} in {rel}")


def build_excerpts() -> dict:
    out = []
    for eid, title, path, anchor, explanation, n in EXCERPTS:
        out.append({"id": eid, "title": title, "path": path, "explanation": explanation,
                    "code": excerpt(path, anchor, n)})
    return {"generatedFrom": "repository source at generation time", "excerpts": out}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "toolVersions.json").write_text(json.dumps(build_tools(), indent=2) + "\n")
    (OUT / "codeExcerpts.json").write_text(json.dumps(build_excerpts(), indent=2) + "\n")
    print(f"wrote {OUT / 'toolVersions.json'} and {OUT / 'codeExcerpts.json'}")


if __name__ == "__main__":
    main()
