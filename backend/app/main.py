"""FastAPI application: routers, middleware (correlation IDs, redacted access logs, latency metrics),
problem responses, and startup safety checks. Interactive docs: /docs (Swagger UI), /openapi.json."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api import (
    access,
    actions,
    approvals,
    audit,
    auth,
    capacity,
    coordination,
    encounters,
    health,
    incidents,
    ingestion,
    operations,
    resources,
    tools,
    transfers,
)
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.telemetry import (
    HTTP_LATENCY,
    configure_logging,
    configure_otel_if_enabled,
    new_correlation_id,
    set_correlation_id,
)

log = logging.getLogger("app.http")

TAGS = [
    {"name": "ops", "description": "Liveness, readiness and metrics."},
    {"name": "auth", "description": "Demo token issuance (dev issuer only) and identity."},
    {"name": "operations", "description": "Operational situation, board and event ingestion."},
    {"name": "capacity", "description": "Deterministic near-term capacity forecasts."},
    {"name": "coordination", "description": "Coordination runs: proposals, pause, resume, cancel."},
    {"name": "resources", "description": "Bed, staff, transport and diagnostic availability."},
    {"name": "transfers", "description": "Transfer drafts and checklist validation."},
    {"name": "approvals", "description": "Role-based approval decisions."},
    {"name": "actions", "description": "Approval-gated execution and reconciliation."},
    {"name": "incidents", "description": "Incident timelines."},
    {"name": "audit", "description": "Hash-chained audit events and export."},
    {"name": "access", "description": "Break-glass access."},
    {"name": "encounters", "description": "Minimum-necessary encounter view."},
    {"name": "ingestion", "description": "Document ingestion and knowledge search (pgvector)."},
    {"name": "tools", "description": "Allowlisted tool catalogue."},
]

DESCRIPTION = """
**Healthcare Emergency Coordination Platform (synthetic data only).**

This API supports *operational coordination* of emergency department capacity: beds, staffing, diagnostics
and transfer logistics. It does **not** diagnose, triage, or recommend treatment. Clinician authority remains
outside the system. Every mutation needs an authorised human approval bound to the exact action, and every
state change is written to a hash-chained audit trail.

Authenticate with `POST /v1/auth/dev-token` (demo issuer, refused when `APP_ENV=production`), then send
`Authorization: Bearer <token>`. Mutating commands accept an `Idempotency-Key` header.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.validate_safety()
    configure_logging(settings.log_level)
    configure_otel_if_enabled(settings)
    if settings.seed_demo:
        from app.db.seed import seed_demo

        await seed_demo()
    log.info("service started", extra={"outcome": "started"})
    yield


_DOCS_SETTINGS = get_settings()
app = FastAPI(
    title="Healthcare Emergency Coordination Platform API",
    version="1.0.0",
    description=DESCRIPTION,
    openapi_tags=TAGS,
    lifespan=lifespan,
    # In production, Swagger, ReDoc and the OpenAPI document are disabled unless FEATURE_PUBLIC_DOCS=true.
    docs_url="/docs" if _DOCS_SETTINGS.docs_enabled else None,
    redoc_url="/redoc" if _DOCS_SETTINGS.docs_enabled else None,
    openapi_url="/openapi.json" if _DOCS_SETTINGS.docs_enabled else None,
)
install_error_handlers(app)


@app.middleware("http")
async def correlation_and_metrics(request: Request, call_next):
    incoming = request.headers.get("x-correlation-id")
    cid = incoming if incoming and len(incoming) <= 64 else new_correlation_id()
    set_correlation_id(cid)
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - started
    route = request.scope.get("route").path if request.scope.get("route") else request.url.path
    HTTP_LATENCY.labels(route=route).observe(elapsed)
    response.headers["X-Correlation-ID"] = cid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    log.info("request", extra={"route": route, "status_code": response.status_code, "outcome": "http"})
    return response


for module in (health, auth, operations, capacity, coordination, resources, transfers, approvals, actions,
               incidents, audit, access, encounters, ingestion, tools):
    app.include_router(module.router)

