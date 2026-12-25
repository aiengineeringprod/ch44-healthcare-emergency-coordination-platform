"""Coordination proposals and run control (pause, resume, cancel). Execution is asynchronous and checkpointed."""

import uuid

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.api.deps import CurrentPrincipal, DbSession, PagingDep, require, write_guard
from app.core.errors import AppError
from app.domain.schemas import CoordinationControlIn, CoordinationProposalIn, Page, RunOut
from app.workflows import service

router = APIRouter(prefix="/v1/coordination", tags=["coordination"])


@router.post("/proposals", status_code=202, summary="Start a coordination run that produces approval-gated proposals",
             dependencies=[require("coordination:propose"), write_guard("proposals")],
             responses={202: {"description": "Run accepted"}, 422: {"description": "Out of operational scope"}})
async def create_proposal(body: CoordinationProposalIn, principal: CurrentPrincipal, session: DbSession) -> JSONResponse:
    run = await service.create_run(session, principal, body)
    await session.commit()
    service.schedule_run(run.id, principal.tenant_id)
    return JSONResponse({"run_id": str(run.id), "incident_id": str(run.incident_id), "status": run.status,
                         "links": {"run": f"/v1/coordination/runs/{run.id}"}}, status_code=202)


@router.get("/runs", summary="List coordination runs (paginated)", dependencies=[require("operations:read")])
async def list_runs(principal: CurrentPrincipal, session: DbSession, paging: PagingDep) -> dict:
    rows, total = await service.list_runs(session, principal, paging.limit, paging.offset)
    return {"page": Page(limit=paging.limit, offset=paging.offset, total=total).model_dump(),
            "items": [{"id": str(r.id), "incident_id": str(r.incident_id), "status": r.status,
                       "created_at": r.created_at.isoformat(), "scenario": r.input.get("scenario")} for r in rows]}


@router.get("/runs/{run_id}", response_model=RunOut, summary="Get run state, agent outputs and proposals",
            dependencies=[require("operations:read")])
async def get_run(run_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession) -> RunOut:
    return await service.run_view(session, principal, run_id)


@router.post("/runs/{run_id}/pause", summary="Request a pause at the next node boundary",
             dependencies=[require("coordination:propose")])
async def pause(run_id: uuid.UUID, body: CoordinationControlIn, principal: CurrentPrincipal, session: DbSession) -> dict:
    run = await service.request_pause(session, principal, run_id, body.reason)
    await session.commit()
    return {"run_id": str(run.id), "status": run.status, "control": run.control}


@router.post("/runs/{run_id}/resume", status_code=202, summary="Resume a paused or timed-out run from its checkpoint",
             dependencies=[require("coordination:propose")])
async def resume(run_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession) -> JSONResponse:
    run = await service.request_resume(session, principal, run_id)
    await session.commit()
    service.schedule_run(run.id, principal.tenant_id)
    return JSONResponse({"run_id": str(run.id), "status": run.status}, status_code=202)


@router.post("/runs/{run_id}/cancel", summary="Cancel a run and its open proposals",
             dependencies=[require("coordination:propose")])
async def cancel(run_id: uuid.UUID, body: CoordinationControlIn, principal: CurrentPrincipal, session: DbSession) -> dict:
    run = await service.request_cancel(session, principal, run_id, body.reason)
    await session.commit()
    return {"run_id": str(run.id), "status": run.status, "control": run.control}


__all__ = ["AppError", "Query", "router"]
