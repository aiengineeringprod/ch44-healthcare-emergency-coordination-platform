"""Redaction of personal, financial, health and credential data.

Applied to logs, audit details and MCP outputs. Minimum-necessary helpers keep only allowlisted keys."""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

SENSITIVE_KEY_PARTS = (
    "name", "dob", "birth", "address", "phone", "email", "ssn", "mrn", "diagnos", "medication",
    "allerg", "condition", "clinical", "note_text", "insurance", "card", "iban", "account",
    "password", "secret", "token", "authorization", "api_key", "apikey", "credential",
)

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bMRN[-: ]?\d{4,}\b", re.IGNORECASE), "[REDACTED:MRN]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED:SSN]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[REDACTED:EMAIL]"),
    (re.compile(r"(?<![\w:.])(?:\+\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?![\w:.])"), "[REDACTED:PHONE]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[REDACTED:CARD]"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"), "[REDACTED:JWT]"),
]


def is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in SENSITIVE_KEY_PARTS)


def redact_text(text: str) -> str:
    out = text
    for pattern, replacement in _PATTERNS:
        out = pattern.sub(replacement, out)
    return out


def redact(value: Any) -> Any:
    """Recursively redact a JSON-like structure."""
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if is_sensitive_key(str(key)):
                result[key] = REDACTED
            else:
                result[key] = redact(item)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return [redact(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def minimum_necessary(record: dict[str, Any], allowed_keys: set[str]) -> dict[str, Any]:
    """Keep only allowlisted keys; everything else is dropped (not merely masked)."""
    return {k: redact(v) for k, v in record.items() if k in allowed_keys}
