"""Shared fixtures. Integration, security, failure and e2e tests run against the real PostgreSQL + pgvector
service (DATABASE_URL). Unit tests need no database. No test calls an external LLM or EHR system."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://coord:coord-local-only@localhost:5544/coord")
os.environ.setdefault("ACTION_TIMEOUT_SECONDS", "0.3")
os.environ.setdefault("GRAPH_NODE_TIMEOUT_SECONDS", "10")
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("SANDBOX_FAULT_MODE", "none")

import httpx
import pytest

from app.core.config import get_settings
from app.core.ratelimit import reset_rate_limits
from app.core.security import DEMO_TENANT, OTHER_TENANT, issue_dev_token

BACKEND = Path(__file__).resolve().parents[1]


def pytest_collection_modifyitems(config, items):
    """Only the integration-style tests need the migrated database; run migrations once per session."""


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    if os.environ.get("SKIP_DB_MIGRATE") == "1":
        yield
        return
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True,
                   env=os.environ.copy(), capture_output=True)
    yield


def auth_headers(role: str, tenant: str = DEMO_TENANT, subject: str | None = None) -> dict[str, str]:
    token = issue_dev_token(get_settings(), role=role, tenant_id=tenant, subject=subject)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def client():
    from app.db.seed import seed_demo
    from app.main import app

    reset_rate_limits()
    await seed_demo()
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def headers():
    return auth_headers


__all__ = ["BACKEND", "DEMO_TENANT", "OTHER_TENANT", "auth_headers"]
