"""Tenant-scoped repository functions. Every query filters on tenant_id; a row from another tenant is
indistinguishable from a missing row and surfaces as 404 at the API boundary."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Action,
    Approval,
    Bed,
    DiagnosticQueue,
    EncounterRef,
    Incident,
    OperationalEvent,
    Resource,
    StaffShift,
    WorkflowRun,
)
from app.domain.operational import (
    BedRecord,
    EncounterRecord,
    EventRecord,
    OperationalData,
    QueueRecord,
    ResourceRecord,
    StaffRecord,
)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


async def load_operational_data(session: AsyncSession, tenant_id: str, as_of: datetime, stale_after: int) -> OperationalData:
    beds = (await session.execute(select(Bed).where(Bed.tenant_id == tenant_id))).scalars().all()
    staff = (await session.execute(select(StaffShift).where(StaffShift.tenant_id == tenant_id))).scalars().all()
    resources = (await session.execute(select(Resource).where(Resource.tenant_id == tenant_id))).scalars().all()
    queues = (await session.execute(select(DiagnosticQueue).where(DiagnosticQueue.tenant_id == tenant_id))).scalars().all()
    events = (await session.execute(select(OperationalEvent).where(OperationalEvent.tenant_id == tenant_id))).scalars().all()
    encounters = (await session.execute(select(EncounterRef).where(EncounterRef.tenant_id == tenant_id))).scalars().all()
    return OperationalData(
        as_of=as_of,
        beds=[BedRecord(b.code, b.department_code, b.bed_class, b.status, b.source, _aware(b.observed_at)) for b in beds],
        staff=[StaffRecord(s.department_code, s.role, s.on_shift, s.required, s.source, _aware(s.observed_at)) for s in staff],
        resources=[ResourceRecord(r.kind, r.code, r.status, r.source, _aware(r.observed_at)) for r in resources],
        queues=[QueueRecord(q.modality, q.queue_length, q.avg_wait_minutes, q.source, _aware(q.observed_at)) for q in queues],
        events=[EventRecord(e.event_type, _aware(e.event_time), e.source) for e in events],
        encounters=[EncounterRecord(e.ref, e.department_code, e.bed_class, e.flow_status, e.wait_minutes,
                                    _aware(e.observed_at)) for e in encounters],
        stale_after_minutes=stale_after,
    )


async def get_encounter(session: AsyncSession, tenant_id: str, ref: str) -> EncounterRef | None:
    return (await session.execute(
        select(EncounterRef).where(EncounterRef.tenant_id == tenant_id, EncounterRef.ref == ref)
    )).scalar_one_or_none()


async def get_incident(session: AsyncSession, tenant_id: str, incident_id: UUID) -> Incident | None:
    return (await session.execute(
        select(Incident).where(Incident.tenant_id == tenant_id, Incident.id == incident_id)
    )).scalar_one_or_none()


async def get_run(session: AsyncSession, tenant_id: str, run_id: UUID) -> WorkflowRun | None:
    return (await session.execute(
        select(WorkflowRun).where(WorkflowRun.tenant_id == tenant_id, WorkflowRun.id == run_id)
    )).scalar_one_or_none()


async def get_action(session: AsyncSession, tenant_id: str, action_id: UUID) -> Action | None:
    return (await session.execute(
        select(Action).where(Action.tenant_id == tenant_id, Action.id == action_id)
    )).scalar_one_or_none()


async def get_approval(session: AsyncSession, tenant_id: str, approval_id: UUID) -> Approval | None:
    return (await session.execute(
        select(Approval).where(Approval.tenant_id == tenant_id, Approval.id == approval_id)
    )).scalar_one_or_none()


async def approval_for_action(session: AsyncSession, tenant_id: str, action_id: UUID) -> Approval | None:
    return (await session.execute(
        select(Approval).where(Approval.tenant_id == tenant_id, Approval.action_id == action_id)
    )).scalar_one_or_none()


async def actions_for_run(session: AsyncSession, tenant_id: str, run_id: UUID) -> list[Action]:
    rows = await session.execute(
        select(Action).where(Action.tenant_id == tenant_id, Action.run_id == run_id).order_by(Action.created_at)
    )
    return list(rows.scalars().all())


async def approvals_for_run(session: AsyncSession, tenant_id: str, run_id: UUID) -> list[Approval]:
    rows = await session.execute(
        select(Approval).join(Action, Action.id == Approval.action_id)
        .where(Approval.tenant_id == tenant_id, Action.run_id == run_id)
    )
    return list(rows.scalars().all())


async def count_rows(session: AsyncSession, model: Any, tenant_id: str) -> int:
    return int((await session.execute(
        select(func.count()).select_from(model).where(model.tenant_id == tenant_id)
    )).scalar_one())


def params_hash(action_type: str, target: str, params: dict[str, Any]) -> str:
    body = json.dumps({"action_type": action_type, "target": target, "params": params},
                      sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def utcnow() -> datetime:
    return datetime.now(UTC)


def ttl(minutes: int) -> datetime:
    return utcnow() + timedelta(minutes=minutes)
