"""Incidents and their timelines (hash-chained audit events, oldest first)."""

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentPrincipal, DbSession, PagingDep, require
from app.core.audit import verify_chain
from app.db.models import AuditEvent, Incident
from app.workflows.service import get_incident_or_404

router = APIRouter(prefix="/v1/incidents", tags=["incidents"])


@router.get("", summary="List incidents (paginated)", dependencies=[require("incidents:read")])
async def list_incidents(principal: CurrentPrincipal, session: DbSession, paging: PagingDep) -> dict:
    rows = (await session.execute(select(Incident).where(Incident.tenant_id == principal.tenant_id)
                                  .order_by(Incident.created_at.desc()).limit(paging.limit).offset(paging.offset))
            ).scalars().all()
    return {"items": [{"id": str(i.id), "title": i.title, "status": i.status,
                       "created_at": i.created_at.isoformat()} for i in rows],
            "page": {"limit": paging.limit, "offset": paging.offset}}


@router.get("/{incident_id}/timeline", summary="Incident timeline from the audit trail",
            dependencies=[require("incidents:read")])
async def timeline(incident_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession) -> dict:
    incident = await get_incident_or_404(session, principal, incident_id)
    events = (await session.execute(select(AuditEvent).where(
        AuditEvent.tenant_id == principal.tenant_id, AuditEvent.incident_id == str(incident.id))
        .order_by(AuditEvent.seq))).scalars().all()
    chain_rows = (await session.execute(select(AuditEvent).where(
        AuditEvent.tenant_id == principal.tenant_id).order_by(AuditEvent.seq))).scalars().all()
    return {
        "incident": {"id": str(incident.id), "title": incident.title, "status": incident.status},
        "chain_valid": verify_chain(list(chain_rows)),
        "events": [{"seq": e.seq, "at": e.created_at.isoformat(), "actor_role": e.actor_role, "action": e.action,
                    "resource_type": e.resource_type, "resource_id": e.resource_id, "decision": e.decision,
                    "outcome": e.outcome, "details": e.details} for e in events],
    }
