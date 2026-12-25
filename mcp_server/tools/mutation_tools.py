"""Mutation MCP tools. They never execute consequential work directly: proposals wait for human approval, and
execution requires the single-use approval token bound to the action and to this service identity."""

from __future__ import annotations

from registry import ALLOWLIST, ExecuteInput, ProposalInput
from guards import check_approval_token_shape, check_scopes
from api_client import call, granted_scopes, new_idempotency_key


def request_coordination_proposal(incident_title: str, scenario: str = "surge") -> dict:
    """Start a coordination run. Produces approval-gated proposals only; nothing is executed."""
    spec = ALLOWLIST["request_coordination_proposal"]
    check_scopes(spec, granted_scopes())
    ProposalInput(incident_title=incident_title, scenario=scenario)
    status, body = call("POST", "/v1/coordination/proposals",
                        json={"incident_title": incident_title, "scenario": scenario}, timeout=spec.timeout_seconds)
    if status != 202:
        return {"error": status, "detail": body.get("detail", "rejected")}
    return {"run_id": body["run_id"], "incident_id": body["incident_id"], "status": body["status"]}


def execute_approved_action(action_id: str, approval_token: str) -> dict:
    """Execute one approved action. A timeout is reported as UNKNOWN_OUTCOME and is never retried here."""
    spec = ALLOWLIST["execute_approved_action"]
    check_scopes(spec, granted_scopes())
    ExecuteInput(action_id=action_id, approval_token=approval_token)
    check_approval_token_shape(approval_token)
    try:
        status, body = call("POST", f"/v1/actions/{action_id}/execute", json={"approval_token": approval_token},
                            idempotency_key=new_idempotency_key(f"mcp-exec-{action_id}"), timeout=spec.timeout_seconds)
    except Exception:  # noqa: BLE001 - timeouts and transport errors are unknown outcomes
        return {"action_id": action_id, "status": "UNKNOWN_OUTCOME",
                "detail": "No response; reconcile through the API before any retry."}
    if status != 200:
        return {"action_id": action_id, "error": status, "detail": body.get("detail", "rejected")}
    return {"action_id": action_id, "status": body.get("status")}
