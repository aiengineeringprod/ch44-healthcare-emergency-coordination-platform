"""MCP contract tests: the registered tool surface, schemas, side-effect classes and approval requirements."""

import pytest

from app_scopes import MCP_SERVICE_SCOPES
from registry import ALLOWLIST
from server import mcp

pytestmark = pytest.mark.contract

EXPECTED_SCOPES = frozenset({
    "operations:read", "resources:read", "incidents:read", "coordination:propose", "actions:execute", "knowledge:read",
})


async def test_registered_tools_match_allowlist_exactly():
    tools = await mcp.list_tools()
    assert {t.name for t in tools} == set(ALLOWLIST)


async def test_tool_input_schemas_are_declared():
    tools = {t.name: t for t in await mcp.list_tools()}
    assert set(tools["execute_approved_action"].inputSchema["required"]) == {"action_id", "approval_token"}
    assert set(tools["request_coordination_proposal"].inputSchema["required"]) == {"incident_title"}
    assert tools["get_incident_timeline"].inputSchema["properties"]["incident_id"]["pattern"]


def test_read_tools_are_read_only_and_mutations_are_declared():
    for name, spec in ALLOWLIST.items():
        if spec.side_effect == "read":
            assert not spec.requires_approval_token and "actions:execute" not in spec.required_scopes
        else:
            assert spec.timeout_seconds > 0
    assert ALLOWLIST["execute_approved_action"].requires_approval_token is True


def test_only_execution_needs_the_approval_token():
    needing = {n for n, s in ALLOWLIST.items() if s.requires_approval_token}
    assert needing == {"execute_approved_action"}


def test_service_identity_scopes_mirror_the_api_role():
    # Mirrors backend/app/core/security.py ROLE_SCOPES['mcp_service']; update both together.
    assert MCP_SERVICE_SCOPES == EXPECTED_SCOPES


def test_every_tool_has_a_description_and_output_contract():
    for spec in ALLOWLIST.values():
        assert spec.description and spec.output_fields
