"""Idempotency keys for mutating commands. The same key with the same request returns the stored response;
the same key with a different request is rejected with 409."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.models import IdempotencyKey


def request_fingerprint(body: Any) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()


async def run_idempotent(
    session: AsyncSession,
    *,
    tenant_id: str,
    key: str | None,
    scope: str,
    body: Any,
    operation: Callable[[], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    if not key:
        raise AppError(400, "IDEMPOTENCY_KEY_REQUIRED", "Bad request", "The Idempotency-Key header is required.")
    if len(key) > 128:
        raise AppError(400, "IDEMPOTENCY_KEY_INVALID", "Bad request", "Idempotency-Key is too long.")
    fingerprint = request_fingerprint(body)
    row = (await session.execute(select(IdempotencyKey).where(
        IdempotencyKey.tenant_id == tenant_id, IdempotencyKey.key == key, IdempotencyKey.scope == scope,
    ))).scalar_one_or_none()
    if row is not None:
        if row.request_hash != fingerprint:
            raise AppError(409, "IDEMPOTENCY_CONFLICT", "Conflict", "Idempotency-Key reused with a different request.")
        return row.response
    result = await operation()
    session.add(IdempotencyKey(
        tenant_id=tenant_id, key=key, scope=scope, request_hash=fingerprint,
        response=result, created_at=datetime.now(UTC),
    ))
    return result
