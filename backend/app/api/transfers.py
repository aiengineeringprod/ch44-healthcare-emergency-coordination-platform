"""Transfer drafts. Drafting is operational; submission happens only through an approved action."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import select

from app.agents import transfer_coordination
from app.api.deps import CurrentPrincipal, DbSession, IdempotencyKey, PagingDep, require, write_guard
from app.core.audit import Actor, record_audit
from app.core.clinical_guard import enforce_operational_scope
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.idempotency import run_idempotent
from app.db.models import Resource, TransferDraft
from app.db.repositories import get_encounter, load_operational_data
from app.domain.schemas import Page, TransferDraftIn

router = APIRouter(prefix="/v1/transfers", tags=["transfers"])


@router.post("/drafts", status_code=201, summary="Create a transfer draft with checklist validation (idempotent)",
             dependencies=[require("transfers:draft"), write_guard("transfers")])
async def create_draft(body: TransferDraftIn, principal: CurrentPrincipal, session: DbSession, key: IdempotencyKey) -> dict:
    enforce_operational_scope(body.destination_facility_code)
    if await get_encounter(session, principal.tenant_id, body.encounter_ref) is None:
        raise AppError(404, "NOT_FOUND", "Not found", "Encounter not found.")
    settings = get_settings()

    async def op() -> dict:
        data = await load_operational_data(session, principal.tenant_id, datetime.now(UTC),
                                           settings.stale_after_minutes)
        transport = any(r.kind == "TRANSPORT" and r.status == "AVAILABLE" for r in data.resources)
        checklist = await transfer_coordination.run(data, body, transport)
        draft = TransferDraft(
            id=uuid.uuid4(), tenant_id=principal.tenant_id, encounter_ref=body.encounter_ref,
            destination_facility_code=body.destination_facility_code,
            checklist=checklist.model_dump(mode="json"), completeness=checklist.completeness,
            status="READY_FOR_APPROVAL" if checklist.ready_for_approval else "DRAFT",
            created_by=principal.subject, created_at=datetime.now(UTC),
        )
        session.add(draft)
        await session.flush()
        await record_audit(session, tenant_id=principal.tenant_id, actor=Actor(principal.subject, principal.role),
                           action="transfer.draft.created", resource_type="transfer_draft", resource_id=str(draft.id),
                           outcome=draft.status.lower(), details={"completeness": checklist.completeness})
        return {"id": str(draft.id), "status": draft.status, "completeness": checklist.completeness,
                "checklist": checklist.model_dump(mode="json")}

    result = await run_idempotent(session, tenant_id=principal.tenant_id, key=key, scope="transfers:draft",
                                  body=body.model_dump(mode="json"), operation=op)
    await session.commit()
    return result


@router.get("/drafts", summary="List transfer drafts (paginated)", dependencies=[require("transfers:read")])
async def list_drafts(principal: CurrentPrincipal, session: DbSession, paging: PagingDep) -> dict:
    rows = (await session.execute(select(TransferDraft).where(TransferDraft.tenant_id == principal.tenant_id)
                                  .order_by(TransferDraft.created_at.desc())
                                  .limit(paging.limit).offset(paging.offset))).scalars().all()
    return {"page": Page(limit=paging.limit, offset=paging.offset, total=len(rows)).model_dump(),
            "items": [{"id": str(d.id), "encounter_ref": d.encounter_ref,
                       "destination_facility_code": d.destination_facility_code, "status": d.status,
                       "completeness": d.completeness} for d in rows]}


__all__ = ["Resource", "enforce_operational_scope", "router"]
