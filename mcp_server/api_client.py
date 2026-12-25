"""Calls the coordination API as the MCP service identity. The token is read from MCP_SERVICE_TOKEN, or issued by
the labelled dev issuer for the mcp_service role in development. It is never logged."""

from __future__ import annotations

import os
import uuid
from functools import lru_cache

import httpx


def _base() -> str:
    return os.environ.get("MCP_API_BASE_URL", "http://127.0.0.1:8044").rstrip("/")


@lru_cache
def _token() -> str:
    configured = os.environ.get("MCP_SERVICE_TOKEN", "").strip()
    if configured:
        return configured
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(f"{_base()}/v1/auth/dev-token", json={"role": "mcp_service"})
        resp.raise_for_status()
        return resp.json()["access_token"]


def granted_scopes() -> frozenset[str]:
    from app_scopes import MCP_SERVICE_SCOPES

    return MCP_SERVICE_SCOPES


def call(method: str, path: str, *, json: dict | None = None, idempotency_key: str | None = None,
         timeout: float = 5.0) -> tuple[int, dict]:
    headers = {"Authorization": f"Bearer {_token()}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    with httpx.Client(timeout=timeout) as client:
        resp = client.request(method, f"{_base()}{path}", json=json, headers=headers)
    try:
        body = resp.json()
    except ValueError:
        body = {"detail": resp.text[:200]}
    return resp.status_code, body


def new_idempotency_key(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4()}"
