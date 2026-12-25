"""MCP tool allowlist. Only tools listed here are registered on the server. Each declares its input model,
required scopes (checked against the service identity), side-effect class, timeout, idempotency and whether an
approval token is required. Read tools cannot mutate; mutation tools require an approval token."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field


class SituationInput(BaseModel):
    pass


class BedAvailabilityInput(BaseModel):
    department_code: str | None = Field(default=None, max_length=32)


class TimelineInput(BaseModel):
    incident_id: str = Field(pattern=r"^[0-9a-f-]{36}$")


class ProposalInput(BaseModel):
    incident_title: str = Field(min_length=3, max_length=120)
    scenario: Literal["surge", "baseline"] = "surge"


class ExecuteInput(BaseModel):
    action_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    approval_token: str = Field(min_length=20, max_length=200, description="Single-use token issued to the approver.")


@dataclass(frozen=True)
class McpToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    required_scopes: frozenset[str]
    side_effect: Literal["read", "mutation"]
    requires_approval_token: bool
    timeout_seconds: float
    idempotent: bool
    output_fields: tuple[str, ...]


ALLOWLIST: dict[str, McpToolSpec] = {
    "get_situation_summary": McpToolSpec(
        name="get_situation_summary",
        description="Factual operational situation: counts, confidence, stale sources and conflicts. No patient data.",
        input_model=SituationInput,
        required_scopes=frozenset({"operations:read"}),
        side_effect="read", requires_approval_token=False, timeout_seconds=5.0, idempotent=True,
        output_fields=("summary", "beds_available", "beds_occupied", "beds_cleaning", "confidence",
                       "stale_sources", "conflicts", "uncertainty"),
    ),
    "get_bed_availability": McpToolSpec(
        name="get_bed_availability",
        description="Bed counts by department and status (minimum necessary: no bed-level identifiers).",
        input_model=BedAvailabilityInput,
        required_scopes=frozenset({"resources:read"}),
        side_effect="read", requires_approval_token=False, timeout_seconds=5.0, idempotent=True,
        output_fields=("beds_by_department",),
    ),
    "get_incident_timeline": McpToolSpec(
        name="get_incident_timeline",
        description="Incident audit timeline: action, decision and outcome per event. Details are withheld.",
        input_model=TimelineInput,
        required_scopes=frozenset({"incidents:read"}),
        side_effect="read", requires_approval_token=False, timeout_seconds=5.0, idempotent=True,
        output_fields=("seq", "at", "action", "decision", "outcome", "resource_type"),
    ),
    "request_coordination_proposal": McpToolSpec(
        name="request_coordination_proposal",
        description="Start a coordination run. Produces approval-gated proposals only; nothing is executed.",
        input_model=ProposalInput,
        required_scopes=frozenset({"coordination:propose"}),
        side_effect="mutation", requires_approval_token=False, timeout_seconds=10.0, idempotent=False,
        output_fields=("run_id", "incident_id", "status"),
    ),
    "execute_approved_action": McpToolSpec(
        name="execute_approved_action",
        description="Execute one action with its single-use approval token. Never retried on timeout.",
        input_model=ExecuteInput,
        required_scopes=frozenset({"actions:execute"}),
        side_effect="mutation", requires_approval_token=True, timeout_seconds=5.0, idempotent=True,
        output_fields=("action_id", "status"),
    ),
}


def spec_for(name: str) -> McpToolSpec:
    spec = ALLOWLIST.get(name)
    if spec is None:
        raise PermissionError(f"tool '{name}' is not allowlisted")
    return spec
