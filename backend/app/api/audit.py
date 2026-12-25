"""Audit events and export. The export includes a chain verification result."""

import csv
import io

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import select

from app.api.deps import CurrentPrincipal, DbSession, PagingDep, require
from app.core.audit import verify_chain
from app.core.redaction import redact
from app.db.models import AuditEvent
from app.domain.schemas import Page

router = APIRouter(prefix="/v1/audit", tags=["audit"])


@router.get("/events", summary="List audit events (paginated)", dependencies=[require("audit:read")])
async def list_events(principal: CurrentPrincipal, session: DbSession, paging: PagingDep) -> dict:
    total_rows = (await session.execute(select(AuditEvent).where(AuditEvent.tenant_id == principal.tenant_id))
                  ).scalars().all()
    rows = sorted(total_rows, key=lambda e: e.seq, reverse=True)[paging.offset: paging.offset + paging.limit]
    return {"page": Page(limit=paging.limit, offset=paging.offset, total=len(total_rows)).model_dump(),
            "items": [{"seq": e.seq, "action": e.action, "actor_role": e.actor_role, "resource_type": e.resource_type,
                       "resource_id": e.resource_id, "decision": e.decision, "outcome": e.outcome,
                       "created_at": e.created_at.isoformat()} for e in rows]}


@router.get("/export", summary="Export the audit trail as JSON or CSV with chain verification",
            dependencies=[require("audit:read")],
            responses={200: {"content": {"text/csv": {}, "application/json": {}}}})
async def export(principal: CurrentPrincipal, session: DbSession,
                 fmt: str = Query(default="json", alias="format", pattern="^(json|csv)$")) -> Response:
    events = (await session.execute(select(AuditEvent).where(AuditEvent.tenant_id == principal.tenant_id)
                                    .order_by(AuditEvent.seq))).scalars().all()
    valid = verify_chain(list(events))
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["seq", "created_at", "actor_role", "action", "resource_type", "resource_id", "decision",
                         "outcome", "hash"])
        for e in events:
            writer.writerow([e.seq, e.created_at.isoformat(), e.actor_role, e.action, e.resource_type,
                             e.resource_id, e.decision or "", e.outcome, e.hash])
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"X-Chain-Valid": str(valid).lower()})
    body = {"chain_valid": valid, "count": len(events),
            "events": [redact({"seq": e.seq, "created_at": e.created_at.isoformat(), "actor_id": e.actor_id,
                               "actor_role": e.actor_role, "action": e.action, "resource_type": e.resource_type,
                               "resource_id": e.resource_id, "incident_id": e.incident_id, "decision": e.decision,
                               "approval_id": e.approval_id, "outcome": e.outcome, "details": e.details,
                               "hash": e.hash, "prev_hash": e.prev_hash}) for e in events]}
    import json

    return Response(json.dumps(body), media_type="application/json")
