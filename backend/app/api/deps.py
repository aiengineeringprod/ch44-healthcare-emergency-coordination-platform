"""Shared FastAPI dependencies: database session, authenticated principal, scope checks, rate limits."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.ratelimit import check_rate_limit
from app.core.security import Principal, get_principal
from app.db.session import get_session

DbSession = Annotated[AsyncSession, Depends(get_session)]
CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def require(scope: str):
    def _dep(principal: CurrentPrincipal) -> Principal:
        principal.require(scope)
        return principal

    return Depends(_dep)


def write_guard(bucket: str):
    def _dep(principal: CurrentPrincipal) -> Principal:
        check_rate_limit(principal, bucket)
        return principal

    return Depends(_dep)


def idempotency_key(idempotency_key_header: Annotated[str | None, Header(alias="Idempotency-Key")] = None) -> str | None:
    return idempotency_key_header


IdempotencyKey = Annotated[str | None, Depends(idempotency_key)]


class Paging:
    def __init__(self, limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0)):
        self.limit = limit
        self.offset = offset


PagingDep = Annotated[Paging, Depends(Paging)]


def not_found(what: str = "Resource") -> AppError:
    return AppError(404, "NOT_FOUND", "Not found", f"{what} not found.")
