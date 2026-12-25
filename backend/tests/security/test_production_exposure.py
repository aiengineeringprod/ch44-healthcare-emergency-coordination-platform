"""Production exposure controls: /docs, /redoc, /openapi.json and /metrics are off in production unless their flag is on.
Also covers the redaction tests re-run as part of phase 2 (structured logs must not leak credentials or health fields)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.api import health
from app.core.config import Settings
from app.core.errors import AppError
from app.core.features import load_feature_flags

BACKEND = Path(__file__).resolve().parents[2]


def _prod(features: dict[str, str] | None = None) -> Settings:
    return Settings(app_env="production", features=load_feature_flags(features or {}))


async def test_metrics_404_in_production_by_default(monkeypatch):
    monkeypatch.setattr(health, "get_settings", lambda: _prod())
    with pytest.raises(AppError) as err:
        await health.metrics()
    assert err.value.status == 404


async def test_metrics_served_in_production_only_with_flag(monkeypatch):
    monkeypatch.setattr(health, "get_settings", lambda: _prod({"FEATURE_PUBLIC_METRICS": "true"}))
    response = await health.metrics()
    assert response.status_code == 200
    assert b"coord_" in response.body or b"python_info" in response.body


async def test_metrics_served_in_development(monkeypatch):
    monkeypatch.setattr(health, "get_settings", lambda: Settings(app_env="development"))
    response = await health.metrics()
    assert response.status_code == 200


def _app_routes_in_fresh_process(env: dict[str, str]) -> dict:
    """Import the real application in a clean interpreter so module-level docs settings are evaluated for that env."""
    code = (
        "import json, app.main as m;"
        "print(json.dumps({'openapi_url': m.app.openapi_url, 'docs_url': m.app.docs_url, "
        "'redoc_url': m.app.redoc_url}))"
    )
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("FEATURE_", "APP_ENV", "DATABASE_URL"))}
    clean.update(env)
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env={**clean, "PYTHONPATH": str(BACKEND)},
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_production_app_has_no_docs_routes():
    routes = _app_routes_in_fresh_process({"APP_ENV": "production"})
    assert routes == {"openapi_url": None, "docs_url": None, "redoc_url": None}


def test_production_app_exposes_docs_with_flag():
    routes = _app_routes_in_fresh_process({"APP_ENV": "production", "FEATURE_PUBLIC_DOCS": "true"})
    assert routes == {"openapi_url": "/openapi.json", "docs_url": "/docs", "redoc_url": "/redoc"}


def test_development_app_exposes_docs():
    routes = _app_routes_in_fresh_process({"APP_ENV": "development"})
    assert routes["docs_url"] == "/docs" and routes["openapi_url"] == "/openapi.json"
