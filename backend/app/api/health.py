"""Liveness, readiness (database and pgvector) and Prometheus metrics."""

from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_sessionmaker

router = APIRouter(tags=["ops"])


@router.get("/healthz", summary="Liveness probe")
async def healthz() -> dict:
    return {"status": "ok"}


@router.get("/readyz", summary="Readiness probe (database and pgvector)",
            responses={503: {"description": "Dependency unavailable"}})
async def readyz() -> dict:
    try:
        async with get_sessionmaker()() as session:
            await session.execute(text("SELECT 1"))
            ext = (await session.execute(text("SELECT extname FROM pg_extension WHERE extname='vector'"))).first()
    except Exception as exc:
        raise AppError(503, "DEPENDENCY_UNAVAILABLE", "Not ready", "Database is not reachable.") from exc
    if ext is None:
        raise AppError(503, "DEPENDENCY_UNAVAILABLE", "Not ready", "pgvector extension is not installed.")
    return {"status": "ready", "database": "ok", "pgvector": "ok"}


@router.get("/metrics", summary="Prometheus metrics (disabled in production unless FEATURE_PUBLIC_METRICS=true)",
            responses={404: {"description": "Metrics disabled in this environment"}})
async def metrics() -> Response:
    if not get_settings().metrics_enabled:
        raise AppError(404, "NOT_FOUND", "Not found", "Metrics are disabled in this environment.")
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
