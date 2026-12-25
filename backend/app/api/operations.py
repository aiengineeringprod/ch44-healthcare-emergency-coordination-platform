"""Operational situation, board and event ingestion."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import select

from app.agents import situation_awareness
from app.api.deps import CurrentPrincipal, DbSession, IdempotencyKey, require, write_guard
from app.core.audit import Actor, record_audit
from app.core.clinical_guard import enforce_operational_scope
from app.core.config import get_settings
from app.core.idempotency import run_idempotent
from app.db.models import Bed, EncounterRef, OperationalEvent
from app.db.repositories import load_operational_data
from app.domain.schemas import EventIn, SituationSnapshot
from app.llm.client import make_llm_client

router = APIRouter(prefix="/v1/operations", tags=["operations"])


@router.get("/situation", response_model=SituationSnapshot, summary="Current operational situation snapshot",
            dependencies=[require("operations:read")])
async def situation(principal: CurrentPrincipal, session: DbSession) -> SituationSnapshot:
    settings = get_settings()
    data = await load_operational_data(session, principal.tenant_id, datetime.now(UTC),
                                       settings.stale_after_minutes)
    return await situation_awareness.run(data, make_llm_client(settings))


@router.get("/board", summary="Operational board: beds, encounters and event counts",
            dependencies=[require("operations:read")])
async def board(principal: CurrentPrincipal, session: DbSession) -> dict:
    beds = (await session.execute(select(Bed).where(Bed.tenant_id == principal.tenant_id))).scalars().all()
    encounters = (await session.execute(select(EncounterRef).where(
        EncounterRef.tenant_id == principal.tenant_id))).scalars().all()
    events = (await session.execute(select(OperationalEvent).where(
        OperationalEvent.tenant_id == principal.tenant_id))).scalars().all()
    by_status: dict[str, int] = {}
    for b in beds:
        by_status[b.status] = by_status.get(b.status, 0) + 1
    flow: dict[str, int] = {}
    for e in encounters:
        flow[e.flow_status] = flow.get(e.flow_status, 0) + 1
    return {
        "beds": [{"code": b.code, "department_code": b.department_code, "bed_class": b.bed_class,
                  "status": b.status, "source": b.source} for b in beds],
        "bed_status_counts": by_status,
        "encounter_flow_counts": flow,
        "events_total": len(events),
        "encounters": [{"ref": e.ref, "department_code": e.department_code, "bed_class": e.bed_class,
                        "flow_status": e.flow_status, "wait_minutes": e.wait_minutes} for e in encounters],
    }


@router.post("/events", status_code=202, summary="Ingest an operational event (idempotent)",
             dependencies=[require("coordination:propose"), write_guard("events")])
async def ingest_event(body: EventIn, principal: CurrentPrincipal, session: DbSession, key: IdempotencyKey) -> dict:
    enforce_operational_scope(str(body.payload))
    now = datetime.now(UTC)

    async def op() -> dict:
        event = OperationalEvent(id=uuid.uuid4(), tenant_id=principal.tenant_id,
                                 event_type=body.event_type, event_time=body.event_time, ingested_at=now,
                                 source=body.source, payload=body.payload, actor_id=principal.subject)
        session.add(event)
        await session.flush()
        await record_audit(session, tenant_id=principal.tenant_id, actor=Actor(principal.subject, principal.role),
                           action="operations.event.ingested", resource_type="operational_event",
                           resource_id=str(event.id), outcome="accepted", details={"event_type": body.event_type})
        return {"accepted": True, "event_id": str(event.id), "event_type": body.event_type}

    result = await run_idempotent(session, tenant_id=principal.tenant_id, key=key, scope="events:create",
                                  body=body.model_dump(mode="json"), operation=op)
    await session.commit()
    return result
