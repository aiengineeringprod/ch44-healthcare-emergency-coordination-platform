"""Demo seeder. Refreshes the synthetic operational snapshot for each demo tenant so that freshness
checks are meaningful on every start. Workflow, approval and audit rows are never deleted by the seeder."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Bed,
    Department,
    DiagnosticQueue,
    EncounterRef,
    Hospital,
    OperationalEvent,
    Resource,
    StaffShift,
)
from app.db.session import get_sessionmaker
from app.fixtures.loader import load_fixture

log = logging.getLogger(__name__)


def _ago(now: datetime, minutes: float) -> datetime:
    return now - timedelta(minutes=minutes)


async def seed_tenant(session: AsyncSession, tenant_id: str, data: dict, now: datetime) -> None:
    hosp = data["hospital"]
    existing = await session.execute(
        Hospital.__table__.select().where(Hospital.tenant_id == tenant_id, Hospital.code == hosp["code"])
    )
    if existing.first() is None:
        session.add(Hospital(id=uuid.uuid4(), tenant_id=tenant_id, code=hosp["code"], name=hosp["name"]))
        await session.flush()

    for table in (Bed, StaffShift, Resource, DiagnosticQueue, EncounterRef, OperationalEvent, Department):
        await session.execute(delete(table).where(table.tenant_id == tenant_id))

    for dept in data["departments"]:
        session.add(Department(
            id=uuid.uuid4(), tenant_id=tenant_id, hospital_id=await _hospital_id(session, tenant_id),
            code=dept["code"], name=dept["name"], bed_class=dept["bed_class"],
        ))
    for bed in data["beds"]:
        session.add(Bed(
            id=uuid.uuid4(), tenant_id=tenant_id, department_code=bed["department"], code=bed["code"],
            bed_class=bed["class"], status=bed["status"], source=bed["source"],
            observed_at=_ago(now, bed["minutes_ago"]), ingested_at=now,
        ))
    for staff in data["staff"]:
        session.add(StaffShift(
            id=uuid.uuid4(), tenant_id=tenant_id, department_code=staff["department"], role=staff["role"],
            on_shift=staff["on_shift"], required=staff["required"], source="ROSTER-sandbox",
            observed_at=_ago(now, staff["minutes_ago"]),
        ))
    for res in data["resources"]:
        session.add(Resource(
            id=uuid.uuid4(), tenant_id=tenant_id, kind=res["kind"], code=res["code"], status=res["status"],
            source="BOARD-sandbox", observed_at=_ago(now, res["minutes_ago"]),
        ))
    for q in data["queues"]:
        session.add(DiagnosticQueue(
            id=uuid.uuid4(), tenant_id=tenant_id, modality=q["modality"], queue_length=q["queue_length"],
            avg_wait_minutes=q["avg_wait_minutes"], source="RIS-sandbox", observed_at=_ago(now, q["minutes_ago"]),
        ))
    for enc in data["encounters"]:
        session.add(EncounterRef(
            id=uuid.uuid4(), tenant_id=tenant_id, ref=enc["ref"], department_code=enc["department"],
            bed_class=enc["class"], flow_status=enc["flow_status"], wait_minutes=enc["wait_minutes"],
            observed_at=_ago(now, enc["minutes_ago"]),
        ))
    for ev in data["events"]:
        session.add(OperationalEvent(
            id=uuid.uuid4(), tenant_id=tenant_id, event_type=ev["event_type"],
            event_time=_ago(now, ev["minutes_ago"]), ingested_at=now, source="ADT-sandbox",
            payload={}, actor_id="seed-loader",
        ))


async def _hospital_id(session: AsyncSession, tenant_id: str) -> uuid.UUID:
    from sqlalchemy import select

    row = (await session.execute(select(Hospital.id).where(Hospital.tenant_id == tenant_id).limit(1))).first()
    if row is None:
        raise RuntimeError(f"hospital missing for tenant {tenant_id}")
    return row.id


async def seed_demo(now: datetime | None = None) -> list[str]:
    fixture = load_fixture()
    current = now or datetime.now(UTC)
    async with get_sessionmaker()() as session:
        for tenant_id, data in fixture["tenants"].items():
            await seed_tenant(session, tenant_id, data, current)
        await session.commit()
    log.info("demo dataset refreshed", extra={"outcome": fixture["dataset_version"]})
    return list(fixture["tenants"].keys())


if __name__ == "__main__":
    asyncio.run(seed_demo())
