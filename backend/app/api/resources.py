"""Resource availability (beds, staff, transport, diagnostic slots)."""

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentPrincipal, DbSession, require
from app.db.models import Bed, DiagnosticQueue, Resource, StaffShift

router = APIRouter(prefix="/v1/resources", tags=["resources"])


@router.get("/availability", summary="Resource availability by department and kind",
            dependencies=[require("resources:read")])
async def availability(principal: CurrentPrincipal, session: DbSession) -> dict:
    t = principal.tenant_id
    beds = (await session.execute(select(Bed).where(Bed.tenant_id == t))).scalars().all()
    staff = (await session.execute(select(StaffShift).where(StaffShift.tenant_id == t))).scalars().all()
    resources = (await session.execute(select(Resource).where(Resource.tenant_id == t))).scalars().all()
    queues = (await session.execute(select(DiagnosticQueue).where(DiagnosticQueue.tenant_id == t))).scalars().all()
    by_dept: dict[str, dict[str, int]] = {}
    for b in beds:
        by_dept.setdefault(b.department_code, {}).setdefault(b.status, 0)
        by_dept[b.department_code][b.status] += 1
    return {
        "beds_by_department": by_dept,
        "staff": [{"department_code": s.department_code, "role": s.role, "on_shift": s.on_shift,
                   "required": s.required, "shortfall": max(0, s.required - s.on_shift)} for s in staff],
        "resources": [{"kind": r.kind, "code": r.code, "status": r.status} for r in resources],
        "diagnostic_queues": [{"modality": q.modality, "queue_length": q.queue_length,
                               "avg_wait_minutes": q.avg_wait_minutes} for q in queues],
    }
