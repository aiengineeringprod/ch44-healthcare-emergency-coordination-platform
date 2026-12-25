"""Sandbox hospital-system adapter. It is the only 'external' system in the demo and it is an in-database
sandbox: no EHR, bed-management or device system is contacted.

Failure injection (SANDBOX_FAULT_MODE) reproduces the unknown-outcome case: the write commits, then the
caller times out. Reconciliation by idempotency key must then find the write; a retry must never double it."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import get_settings
from app.db.models import Bed, EncounterRef, SandboxOutbox, StaffShift
from app.db.session import get_sessionmaker

ADAPTER_SOURCE = "ADT-sandbox"


def idempotency_key_for(action_id: uuid.UUID) -> str:
    return f"action:{action_id}"


async def _apply_board_change(session, tenant_id: str, action_type: str, params: dict[str, Any]) -> None:
    if action_type == "allocate_bed":
        await session.execute(
            update(Bed).where(Bed.tenant_id == tenant_id, Bed.code == params["bed_code"], Bed.source == ADAPTER_SOURCE)
            .values(status="OCCUPIED", observed_at=datetime.now(UTC))
        )
        await session.execute(
            update(EncounterRef).where(EncounterRef.tenant_id == tenant_id, EncounterRef.ref == params["encounter_ref"])
            .values(flow_status="ADMITTED", wait_minutes=0)
        )
    elif action_type == "reassign_staff":
        for dept, delta in ((params["from_department"], -params["count"]), (params["to_department"], params["count"])):
            row = (await session.execute(select(StaffShift).where(
                StaffShift.tenant_id == tenant_id, StaffShift.department_code == dept, StaffShift.role == params["role"]
            ))).scalar_one_or_none()
            if row is not None:
                row.on_shift = row.on_shift + delta
    elif action_type == "submit_transfer":
        await session.execute(
            update(EncounterRef).where(EncounterRef.tenant_id == tenant_id, EncounterRef.ref == params["encounter_ref"])
            .values(flow_status="TRANSFER_SUBMITTED")
        )
    else:
        raise ValueError(f"unsupported sandbox action {action_type}")


async def apply(*, tenant_id: str, action_id: uuid.UUID, action_type: str, params: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    key = idempotency_key_for(action_id)
    fault = settings.sandbox_fault_mode
    if fault == "timeout_before_write":
        # Nothing is written; the caller's timeout fires. Reconciliation will find no record.
        await asyncio.sleep(settings.action_timeout_seconds * 3)
    # The external write uses its own transaction, as a real remote system would.
    async with get_sessionmaker()() as session:
        existing = (await session.execute(
            select(SandboxOutbox.id).where(SandboxOutbox.idempotency_key == key)
        )).first()
        if existing is None:
            await _apply_board_change(session, tenant_id, action_type, params)
            stmt = pg_insert(SandboxOutbox).values(
                id=uuid.uuid4(), tenant_id=tenant_id, idempotency_key=key, action_id=action_id,
                action_type=action_type, payload=params, applied_at=datetime.now(UTC),
            ).on_conflict_do_nothing(index_elements=["idempotency_key"])
            await session.execute(stmt)
        await session.commit()
    if fault == "timeout_after_write":
        await asyncio.sleep(settings.action_timeout_seconds * 3)
    return {"applied": True, "idempotency_key": key, "system": "sandbox-hospital-adapter"}


async def reconcile(*, tenant_id: str, action_id: uuid.UUID) -> bool:
    """True when the external system holds the write for this idempotency key."""
    async with get_sessionmaker()() as session:
        row = (await session.execute(select(SandboxOutbox.id).where(
            SandboxOutbox.tenant_id == tenant_id, SandboxOutbox.idempotency_key == idempotency_key_for(action_id)
        ))).first()
        return row is not None
