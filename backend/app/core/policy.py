"""Isolated policy interface. The built-in engine is the default; an OPA adapter can implement
the same Protocol. Decisions are enforced by API handlers and MCP tools, never by prompts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.core.security import Principal

POLICY_VERSION = "builtin-policy-v1"

# action_type -> role that must approve (incident_commander may approve resource actions only)
APPROVER_ROLE_FOR_ACTION: dict[str, str] = {
    "allocate_bed": "bed_manager",
    "reassign_staff": "incident_commander",
    "submit_transfer": "clinician_approver",
}
RESOURCE_ACTIONS_COMMANDER_OVERRIDE = {"allocate_bed", "reassign_staff"}


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    policy_version: str = POLICY_VERSION


class PolicyEngine(Protocol):
    def can_decide_approval(self, principal: Principal, action_type: str, requester: str) -> Decision: ...

    def can_execute(self, principal: Principal, requester: str) -> Decision: ...


class BuiltinPolicyEngine:
    def can_decide_approval(self, principal: Principal, action_type: str, requester: str) -> Decision:
        if not principal.has("approvals:decide"):
            return Decision(False, "role lacks approvals:decide")
        if principal.subject == requester:
            return Decision(False, "separation of duties: requester cannot approve own action")
        required = APPROVER_ROLE_FOR_ACTION.get(action_type)
        if required is None:
            return Decision(False, f"action type '{action_type}' is not approvable")
        if principal.role == required:
            return Decision(True, "required approver role")
        if principal.role == "incident_commander" and action_type in RESOURCE_ACTIONS_COMMANDER_OVERRIDE:
            return Decision(True, "incident commander override for resource action")
        return Decision(False, f"action requires role '{required}'")

    def can_execute(self, principal: Principal, requester: str) -> Decision:
        if not principal.has("actions:execute"):
            return Decision(False, "role lacks actions:execute")
        if principal.subject != requester:
            return Decision(False, "approval token is bound to its requester")
        return Decision(True, "requester executes its approved action")


_default = BuiltinPolicyEngine()


def get_policy_engine() -> PolicyEngine:
    return _default
