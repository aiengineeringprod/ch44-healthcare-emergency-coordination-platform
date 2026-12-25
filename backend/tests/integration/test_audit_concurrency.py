"""Regression: concurrent audit appends for one tenant must not collide on UNIQUE (tenant_id, seq).
Found by the phase 2 load test (POST /v1/operations/events returned 500 under concurrency). Real PostgreSQL."""

import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.core.audit import Actor, record_audit, verify_chain
from app.db.models import AuditEvent
from app.db.session import get_sessionmaker

pytestmark = pytest.mark.integration


async def _append(tenant: str, i: int) -> None:
    async with get_sessionmaker()() as session:
        await record_audit(session, tenant_id=tenant, actor=Actor(subject="load-test", role="ed_coordinator"),
                           action="test.concurrent", resource_type="test", resource_id=str(i), outcome="ok")
        await session.commit()


async def test_concurrent_audit_appends_keep_unique_contiguous_chain():
    tenant = f"tenant-concurrency-{uuid.uuid4().hex[:8]}"
    results = await asyncio.gather(*(_append(tenant, i) for i in range(25)), return_exceptions=True)
    failures = [r for r in results if isinstance(r, Exception)]
    assert failures == [], failures

    async with get_sessionmaker()() as session:
        rows = (await session.execute(select(AuditEvent).where(AuditEvent.tenant_id == tenant))).scalars().all()
    assert sorted(r.seq for r in rows) == list(range(1, 26))
    assert verify_chain(rows)
