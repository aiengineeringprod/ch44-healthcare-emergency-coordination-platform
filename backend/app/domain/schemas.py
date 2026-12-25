"""Pydantic v2 domain schemas: request/response models and versioned agent output contracts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

AGENT_SCHEMA_VERSION = "1.0"


class BedStatus(StrEnum):
    AVAILABLE = "AVAILABLE"
    OCCUPIED = "OCCUPIED"
    CLEANING = "CLEANING"
    BLOCKED = "BLOCKED"


class ActionType(StrEnum):
    ALLOCATE_BED = "allocate_bed"
    REASSIGN_STAFF = "reassign_staff"
    SUBMIT_TRANSFER = "submit_transfer"


class ActionStatus(StrEnum):
    PROPOSED = "PROPOSED"
    APPROVED = "APPROVED"
    EXECUTING = "EXECUTING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CONSUMED = "CONSUMED"
    EXPIRED = "EXPIRED"


class RunStatus(StrEnum):
    CREATED = "CREATED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    TIMED_OUT = "TIMED_OUT"
    FAILED = "FAILED"


class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str
    event_time: datetime | None = None
    ingested_at: datetime | None = None


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ref_type: str
    ref_id: str
    freshness_minutes: float | None = None
    provenance: Provenance


class AgentOutput(BaseModel):
    """Every agent output carries evidence, confidence, uncertainty and provenance."""

    model_config = ConfigDict(extra="forbid")
    agent_name: str
    schema_version: str = AGENT_SCHEMA_VERSION
    confidence: float = Field(ge=0.0, le=1.0)
    uncertainty: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    stale_sources: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)


class SituationSnapshot(AgentOutput):
    agent_name: Literal["situation_awareness"] = "situation_awareness"
    summary: str
    beds_available: int
    beds_occupied: int
    beds_cleaning: int
    beds_conflicting: list[str] = Field(default_factory=list)
    encounters_waiting_bed: int
    encounters_waiting_transfer: int


class CapacityForecastResult(AgentOutput):
    agent_name: Literal["capacity_forecast"] = "capacity_forecast"
    scenario: str
    horizon_hours: int
    arrival_rate_per_hour: float
    projected_demand_beds: float
    available_beds: int
    beds_short: float
    pressure_index: float


class BottleneckFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    severity: Literal["low", "medium", "high"]
    description: str
    depends_on: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)


class BottleneckReport(AgentOutput):
    agent_name: Literal["patient_flow"] = "patient_flow"
    findings: list[BottleneckFinding] = Field(default_factory=list)


class ResourceMatchResult(AgentOutput):
    agent_name: Literal["resource_matching"] = "resource_matching"
    bed_matches: list[dict[str, Any]] = Field(default_factory=list)
    staff_reallocations: list[dict[str, Any]] = Field(default_factory=list)
    transport_match: dict[str, Any] | None = None
    infeasible: list[str] = Field(default_factory=list)


class TransferChecklist(AgentOutput):
    agent_name: Literal["transfer_coordination"] = "transfer_coordination"
    encounter_ref: str | None = None
    destination_facility_code: str | None = None
    items: dict[str, bool] = Field(default_factory=dict)
    missing: list[str] = Field(default_factory=list)
    completeness: float = 0.0
    ready_for_approval: bool = False
    clinician_approval_required: bool = True


class GovernanceReport(AgentOutput):
    agent_name: Literal["governance_audit"] = "governance_audit"
    checks: dict[str, bool] = Field(default_factory=dict)
    passed: bool = True
    notes: list[str] = Field(default_factory=list)


# ---------- Request models ----------

class DevTokenIn(BaseModel):
    role: str = Field(examples=["bed_manager"])
    tenant_id: str = Field(default="tenant-demo-a")
    subject: str | None = None


class EventIn(BaseModel):
    event_type: Literal["ADMISSION_REQUEST", "DISCHARGE", "BED_STATUS", "DIAGNOSTIC_ENQUEUE", "TRANSPORT_REQUEST"]
    event_time: datetime
    source: str = Field(default="ADT-sandbox", max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)


class TransferDraftIn(BaseModel):
    encounter_ref: str = Field(pattern=r"^PT-SYN-\d{4,}$", examples=["PT-SYN-0007"])
    destination_facility_code: str = Field(min_length=2, max_length=16)
    receiving_capability_confirmed: bool = False
    transport_booked: bool = False
    records_packet_ready: bool = False


class CoordinationProposalIn(BaseModel):
    incident_title: str = Field(min_length=3, max_length=120)
    scenario: Literal["surge", "baseline"] = "surge"
    transfer: TransferDraftIn | None = None
    operator_notes: str | None = Field(default=None, max_length=500)


class ApprovalDecisionIn(BaseModel):
    approval_id: UUID
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=3, max_length=300)


class ExecuteIn(BaseModel):
    approval_token: str = Field(min_length=20, max_length=200)


class BreakGlassIn(BaseModel):
    reason: str = Field(min_length=20, max_length=300)
    minutes: int = Field(default=15, ge=1, le=30)


class IngestionRunIn(BaseModel):
    source_set: Literal["synthetic-docs"] = "synthetic-docs"


class CoordinationControlIn(BaseModel):
    reason: str = Field(default="operator request", max_length=200)


class IncidentIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)


# ---------- Response models ----------

class Page(BaseModel):
    limit: int
    offset: int
    total: int


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in_minutes: int
    issuer: str
    role: str
    scopes: list[str]


class ProblemOut(BaseModel):
    type: str
    title: str
    status: int
    detail: str
    code: str
    correlation_id: str
    instance: str | None = None


class ApprovalOut(BaseModel):
    id: UUID
    action_id: UUID
    action_type: str
    target: str
    status: str
    required_role: str
    requester_id: str
    approver_id: str | None = None
    expires_at: datetime
    decided_at: datetime | None = None
    decision_reason: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class ApprovalDecisionOut(BaseModel):
    approval: ApprovalOut
    approval_token: str | None = Field(
        default=None, description="Returned once to the approver; bound to the action and requester."
    )


class ActionOut(BaseModel):
    id: UUID
    run_id: UUID | None
    action_type: str
    target: str
    status: str
    params: dict[str, Any]
    outcome: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class RunOut(BaseModel):
    id: UUID
    incident_id: UUID
    status: str
    completed_nodes: list[str]
    outputs: dict[str, Any]
    actions: list[ActionOut] = Field(default_factory=list)
    approvals: list[ApprovalOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    correlation_id: str
