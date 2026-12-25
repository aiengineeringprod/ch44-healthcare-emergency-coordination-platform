"""LangGraph orchestrator for the coordination run.

Graph: situation_awareness -> capacity_forecast -> patient_flow -> resource_matching -> transfer_coordination
       -> propose_actions -> governance_audit -> END

Control and durability:
  * Every node is wrapped. Before a node runs, the wrapper reads the run's control flag from PostgreSQL:
    PAUSE raises RunPaused and CANCEL raises RunCancelled, so the graph stops at a node boundary.
  * Each completed node writes a checkpoint (completed nodes + outputs + actions) to workflow_runs.checkpoint.
    Resume re-enters the graph and skips completed nodes. PostgreSQL is the source of truth; no Redis.
  * Each node has a timeout (GRAPH_NODE_TIMEOUT_SECONDS). A timeout moves the run to TIMED_OUT.
  * Agents only produce proposals. Only propose_actions creates Action/Approval rows, and nothing executes here.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import uuid
from datetime import datetime
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import select

from app.agents import (
    capacity_forecast,
    governance_audit,
    patient_flow,
    resource_matching,
    situation_awareness,
    transfer_coordination,
)
from app.core.audit import Actor, record_audit
from app.core.config import get_settings
from app.core.policy import APPROVER_ROLE_FOR_ACTION
from app.core.telemetry import AGENT_TRANSITIONS, tracer
from app.db.models import Action, Approval, AuditEvent, WorkflowRun
from app.db.repositories import (
    load_operational_data,
    params_hash,
    ttl,
    utcnow,
)
from app.db.session import get_sessionmaker
from app.domain.schemas import TransferDraftIn
from app.llm.client import LLMClient, make_llm_client

log = logging.getLogger(__name__)

NODE_ORDER = [
    "situation_awareness",
    "capacity_forecast",
    "patient_flow",
    "resource_matching",
    "transfer_coordination",
    "propose_actions",
    "governance_audit",
]


class RunPaused(Exception):
    pass


class RunCancelled(Exception):
    pass


class NodeTimeout(Exception):
    def __init__(self, node: str):
        super().__init__(f"node '{node}' exceeded its timeout")
        self.node = node


class CoordState(TypedDict):
    completed: list[str]
    outputs: dict[str, Any]
    actions: list[dict[str, Any]]


class RunContext:
    """Immutable inputs for one execution of a run (not persisted in graph state)."""

    def __init__(self, *, run_id: uuid.UUID, tenant_id: str, actor: Actor, scenario: str,
                 transfer: dict | None, as_of: datetime, llm: LLMClient | None = None):
        self.run_id = run_id
        self.tenant_id = tenant_id
        self.actor = actor
        self.scenario = scenario
        self.transfer = transfer
        self.as_of = as_of
        self.llm = llm or make_llm_client(get_settings())


async def _control_flag(run_id: uuid.UUID, tenant_id: str) -> str | None:
    async with get_sessionmaker()() as session:
        row = (await session.execute(select(WorkflowRun.control).where(
            WorkflowRun.id == run_id, WorkflowRun.tenant_id == tenant_id))).first()
        return row[0] if row else None


async def _checkpoint(ctx: RunContext, state: CoordState, node: str) -> None:
    async with get_sessionmaker()() as session:
        run = (await session.execute(select(WorkflowRun).where(
            WorkflowRun.id == ctx.run_id, WorkflowRun.tenant_id == ctx.tenant_id))).scalar_one()
        run.checkpoint = {
            "completed": state["completed"],
            "outputs": state["outputs"],
            "actions": state["actions"],
            "as_of": ctx.as_of.isoformat(),
        }
        run.updated_at = utcnow()
        await record_audit(
            session, tenant_id=ctx.tenant_id, actor=ctx.actor, action="coordination.node.completed",
            resource_type="workflow_run", resource_id=str(ctx.run_id), incident_id=str(run.incident_id),
            outcome="succeeded", details={"node": node},
        )
        await session.commit()


# ---------- node implementations (thin adapters from state to agents) ----------

async def _load(ctx: RunContext):
    settings = get_settings()
    async with get_sessionmaker()() as session:
        return await load_operational_data(session, ctx.tenant_id, ctx.as_of, settings.stale_after_minutes)


async def _situation(state: CoordState, ctx: RunContext) -> dict:
    out = await situation_awareness.run(await _load(ctx), ctx.llm)
    return {"outputs": {"situation_awareness": out.model_dump(mode="json")}}


async def _forecast(state: CoordState, ctx: RunContext) -> dict:
    out = await capacity_forecast.run(await _load(ctx), ctx.scenario)
    return {"outputs": {"capacity_forecast": out.model_dump(mode="json")}}


async def _flow(state: CoordState, ctx: RunContext) -> dict:
    out = await patient_flow.run(await _load(ctx))
    return {"outputs": {"patient_flow": out.model_dump(mode="json")}}


async def _matching(state: CoordState, ctx: RunContext) -> dict:
    out = await resource_matching.run(await _load(ctx))
    return {"outputs": {"resource_matching": out.model_dump(mode="json")}}


async def _transfer(state: CoordState, ctx: RunContext) -> dict:
    data = await _load(ctx)
    transport_available = any(r.kind == "TRANSPORT" and r.status == "AVAILABLE" for r in data.resources)
    draft = TransferDraftIn(**ctx.transfer) if ctx.transfer else None
    out = await transfer_coordination.run(data, draft, transport_available)
    return {"outputs": {"transfer_coordination": out.model_dump(mode="json")}}


def _proposal(action_type: str, target: str, params: dict[str, Any], key: str, depends: list[str],
              approver_role: str) -> dict[str, Any]:
    full = {**params, "_key": key, "_depends_on": depends}
    return {
        "id": str(uuid.uuid4()),
        "action_type": action_type,
        "target": target,
        "params": full,
        "params_hash": params_hash(action_type, target, full),
        "required_role": approver_role,
        "requires_approval": True,
        "status": "PROPOSED",
    }


async def _propose(state: CoordState, ctx: RunContext) -> dict:
    outputs = state["outputs"]
    matching = outputs.get("resource_matching", {})
    transfer = outputs.get("transfer_coordination", {})
    proposals: list[dict[str, Any]] = []

    for r in matching.get("staff_reallocations", []):
        key = f"reassign_staff:{r['from_department']}->{r['to_department']}:{r['role']}:{r['count']}"
        proposals.append(_proposal(
            "reassign_staff", r["to_department"],
            {"role": r["role"], "from_department": r["from_department"], "to_department": r["to_department"],
             "count": r["count"]},
            key, [], APPROVER_ROLE_FOR_ACTION["reassign_staff"],
        ))
    for m in matching.get("bed_matches", []):
        proposals.append(_proposal(
            "allocate_bed", m["bed_code"], m["params"], f"allocate_bed:{m['bed_code']}",
            list(m.get("requires", [])), APPROVER_ROLE_FOR_ACTION["allocate_bed"],
        ))
    if transfer.get("ready_for_approval") and transfer.get("encounter_ref"):
        transport = matching.get("transport_match") or {}
        proposals.append(_proposal(
            "submit_transfer", transfer["encounter_ref"],
            {"encounter_ref": transfer["encounter_ref"],
             "destination_facility_code": transfer["destination_facility_code"],
             "transport_resource": transport.get("resource_code")},
            f"submit_transfer:{transfer['encounter_ref']}", [], APPROVER_ROLE_FOR_ACTION["submit_transfer"],
        ))

    async with get_sessionmaker()() as session:
        run = (await session.execute(select(WorkflowRun).where(
            WorkflowRun.id == ctx.run_id, WorkflowRun.tenant_id == ctx.tenant_id))).scalar_one()
        now = utcnow()
        for p in proposals:
            action = Action(
                id=uuid.UUID(p["id"]), tenant_id=ctx.tenant_id, run_id=ctx.run_id, action_type=p["action_type"],
                target=p["target"], params=p["params"], params_hash=p["params_hash"], status="PROPOSED",
                created_at=now, updated_at=now,
            )
            approval = Approval(
                id=uuid.uuid4(), tenant_id=ctx.tenant_id, action_id=action.id, status="PENDING",
                required_role=p["required_role"], requester_id=ctx.actor.subject,
                expires_at=ttl(get_settings().approval_ttl_minutes), created_at=now,
            )
            session.add(action)
            session.add(approval)
            p["approval_id"] = str(approval.id)
            p["expires_at"] = approval.expires_at.isoformat()
            await record_audit(
                session, tenant_id=ctx.tenant_id, actor=ctx.actor, action="coordination.action.proposed",
                resource_type="action", resource_id=str(action.id), incident_id=str(run.incident_id),
                decision="pending_approval", approval_id=str(approval.id), outcome="proposed",
                details={"action_type": p["action_type"], "target": p["target"], "depends_on": p["params"]["_depends_on"]},
            )
        await session.commit()
    return {"actions": state["actions"] + proposals, "outputs": {"proposals": {"count": len(proposals)}}}


async def _governance(state: CoordState, ctx: RunContext) -> dict:
    data = await _load(ctx)
    async with get_sessionmaker()() as session:
        count = len((await session.execute(select(AuditEvent.id).where(
            AuditEvent.tenant_id == ctx.tenant_id))).all())
    typed = {k: v for k, v in state["outputs"].items() if k in {
        "situation_awareness", "capacity_forecast", "patient_flow", "resource_matching", "transfer_coordination"}}
    out = await governance_audit.run(actions=state["actions"], outputs=typed, audit_event_count=count, data=data)
    return {"outputs": {"governance_audit": out.model_dump(mode="json")}}


NODE_FUNCS = {
    "situation_awareness": _situation,
    "capacity_forecast": _forecast,
    "patient_flow": _flow,
    "resource_matching": _matching,
    "transfer_coordination": _transfer,
    "propose_actions": _propose,
    "governance_audit": _governance,
}


def _wrap(name: str, ctx: RunContext):
    async def node(state: CoordState) -> dict:
        if name in state["completed"]:
            return {}
        flag = await _control_flag(ctx.run_id, ctx.tenant_id)
        if flag == "CANCEL":
            raise RunCancelled(name)
        if flag == "PAUSE":
            raise RunPaused(name)
        settings = get_settings()
        with tracer.start_as_current_span(f"coordination.node.{name}") as span:
            span.set_attribute("workflow_id", str(ctx.run_id))
            span.set_attribute("agent_name", name)
            try:
                update = await asyncio.wait_for(NODE_FUNCS[name](state, ctx),
                                                timeout=settings.graph_node_timeout_seconds)
            except TimeoutError as exc:
                AGENT_TRANSITIONS.labels(agent=name, outcome="timeout").inc()
                raise NodeTimeout(name) from exc
        AGENT_TRANSITIONS.labels(agent=name, outcome="completed").inc()
        new_state: CoordState = {
            "completed": state["completed"] + [name],
            "outputs": {**state["outputs"], **update.get("outputs", {})},
            "actions": update.get("actions", state["actions"]),
        }
        await _checkpoint(ctx, new_state, name)
        return {"completed": new_state["completed"], "outputs": new_state["outputs"], "actions": new_state["actions"]}

    return node


def build_graph(ctx: RunContext):
    graph = StateGraph(CoordState)
    for name in NODE_ORDER:
        graph.add_node(name, _wrap(name, ctx))
    graph.set_entry_point(NODE_ORDER[0])
    for a, b in itertools.pairwise(NODE_ORDER):
        graph.add_edge(a, b)
    graph.add_edge(NODE_ORDER[-1], END)
    return graph.compile()


def initial_state(checkpoint: dict[str, Any] | None) -> CoordState:
    cp = checkpoint or {}
    return {"completed": list(cp.get("completed", [])), "outputs": dict(cp.get("outputs", {})),
            "actions": list(cp.get("actions", []))}


async def run_graph(ctx: RunContext, checkpoint: dict[str, Any] | None) -> CoordState:
    graph = build_graph(ctx)
    return await graph.ainvoke(initial_state(checkpoint))


