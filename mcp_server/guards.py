"""Enforcement that lives in the MCP server, not in prompts: scope checks, approval-token shape checks,
minimum-necessary projection of outputs, and redaction of anything that looks like personal or health data."""

from __future__ import annotations

import re
from typing import Any

from registry import McpToolSpec

REDACTED = "[REDACTED]"
_SENSITIVE = re.compile(
    r"(MRN[-: ]?\d{4,})|(\b\d{3}-\d{2}-\d{4}\b)|([\w.+-]+@[\w-]+\.[\w.]+)|(Bearer\s+\S+)|(eyJ[\w-]+\.[\w-]+\.[\w-]+)",
    re.I,
)
_SENSITIVE_KEYS = ("name", "diagnos", "dob", "phone", "email", "note", "clinical", "token", "secret", "mrn")


def check_scopes(spec: McpToolSpec, granted: frozenset[str]) -> None:
    missing = spec.required_scopes - granted
    if missing:
        raise PermissionError(f"service identity lacks scope(s): {', '.join(sorted(missing))}")


def check_approval_token_shape(token: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_\-]{30,200}", token or ""):
        raise PermissionError("approval token is malformed")


def redact_text(value: str) -> str:
    return _SENSITIVE.sub(REDACTED, value)


def project(record: dict[str, Any], allowed: tuple[str, ...]) -> dict[str, Any]:
    """Minimum necessary: keep allowlisted keys only, then redact remaining string values."""
    out: dict[str, Any] = {}
    for key in allowed:
        if key not in record:
            continue
        if any(part in key.lower() for part in _SENSITIVE_KEYS):
            out[key] = REDACTED
        else:
            out[key] = _clean(record[key])
    return out


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items() if not any(p in k.lower() for p in _SENSITIVE_KEYS)}
    return value
