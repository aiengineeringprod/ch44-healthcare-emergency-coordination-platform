"""Scopes granted to the MCP service identity. Mirrors the mcp_service role in the API (backend/app/core/security.py);
a contract test in mcp_server/tests keeps the two in step."""

MCP_SERVICE_SCOPES = frozenset({
    "operations:read", "resources:read", "incidents:read", "coordination:propose", "actions:execute", "knowledge:read",
})
