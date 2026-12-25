"""Read tools. Output is minimum-necessary: only allowlisted fields, never names, identifiers or notes."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.redaction import minimum_necessary
from app.core.security import BREAK_GLASS_SCOPE, Principal
from app.db.models import BreakGlassGrant
from app.db.repositories import get_encounter
from app.tools.registry import get_tool


async def active_break_glass(session: AsyncSession, principal: Principal) -> BreakGlassGrant | None:
    now = datetime.now(UTC)
    rows = await session.execute(
        select(BreakGlassGrant).where(
            BreakGlassGrant.tenant_id == principal.tenant_id,
            BreakGlassGrant.subject == principal.subject,
            BreakGlassGrant.expires_at > now,
        ).order_by(BreakGlassGrant.expires_at.desc())
    )
    return rows.scalars().first()


async def read_encounter(session: AsyncSession, principal: Principal, encounter_ref: str) -> dict:
    spec = get_tool("read_encounter_minimum_necessary")
    if not (principal.has(BREAK_GLASS_SCOPE) or await active_break_glass(session, principal)):
        raise AppError(403, "BREAK_GLASS_REQUIRED", "Forbidden",
                       "Encounter-level views require an active break-glass grant with a recorded reason.")
    enc = await get_encounter(session, principal.tenant_id, encounter_ref)
    if enc is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Encounter not found.")
    record = {
        "ref": enc.ref,
        "department_code": enc.department_code,
        "bed_class": enc.bed_class,
        "flow_status": enc.flow_status,
        "wait_minutes": enc.wait_minutes,
        "name": "dropped-by-minimum-necessary",
    }
    return minimum_necessary(record, set(spec.output_fields))
