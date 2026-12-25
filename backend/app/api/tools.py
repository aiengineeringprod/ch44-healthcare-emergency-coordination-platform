"""Tool allowlist catalogue (read-only). Shows each tool's schemas, scopes, side effects and approval needs."""

from fastapi import APIRouter

from app.api.deps import CurrentPrincipal, require
from app.tools.registry import tool_catalogue

router = APIRouter(prefix="/v1/tools", tags=["tools"])


@router.get("", summary="List allowlisted tools with schemas, scopes and side-effect class",
            dependencies=[require("knowledge:read")])
async def catalogue(principal: CurrentPrincipal) -> dict:
    return {"items": tool_catalogue()}
