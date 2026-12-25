"""Coordination MCP server (official MCP Python SDK, FastMCP). Streamable HTTP on port 9000.

Registration is allowlist-driven: a tool is exposed only if it is in registry.ALLOWLIST and its implementation
is listed below. Authorization is enforced in tool code (scopes, token shape) and again by the API."""

from __future__ import annotations

import logging
import os

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from registry import ALLOWLIST
from tools import mutation_tools, read_tools

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format='{"logger":"%(name)s","message":"%(message)s"}')

mcp = FastMCP("healthcare-coordination", host="0.0.0.0", port=int(os.environ.get("MCP_HTTP_PORT", "9000")))

_IMPLEMENTATIONS = {
    "get_situation_summary": read_tools.get_situation_summary,
    "get_bed_availability": read_tools.get_bed_availability,
    "get_incident_timeline": read_tools.get_incident_timeline,
    "request_coordination_proposal": mutation_tools.request_coordination_proposal,
    "execute_approved_action": mutation_tools.execute_approved_action,
}


def _register() -> None:
    for name, spec in ALLOWLIST.items():
        fn = _IMPLEMENTATIONS[name]
        mcp.add_tool(fn, name=name, description=spec.description)


_register()


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(request: Request) -> JSONResponse:  # noqa: ARG001
    return JSONResponse({"status": "ok", "tools": sorted(ALLOWLIST)})


def main() -> None:
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
