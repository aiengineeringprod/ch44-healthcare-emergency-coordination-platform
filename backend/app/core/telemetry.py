"""Structured JSON logs (redacted), correlation IDs, OpenTelemetry spans and Prometheus metrics."""

from __future__ import annotations

import contextvars
import json
import logging
import uuid
from datetime import UTC, datetime

from opentelemetry import trace
from prometheus_client import Counter, Histogram

from app.core.redaction import redact

_correlation: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="")
tracer = trace.get_tracer("healthcare-coordination")

WORKFLOW_RUNS = Counter("coord_workflow_runs_total", "Workflow runs by terminal status", ["status"])
AGENT_TRANSITIONS = Counter("coord_agent_transitions_total", "Agent node transitions", ["agent", "outcome"])
APPROVALS = Counter("coord_approvals_total", "Approval decisions", ["decision"])
TOOL_FAILURES = Counter("coord_tool_failures_total", "Tool or adapter failures", ["tool"])
POLICY_DENIALS = Counter("coord_policy_denials_total", "Policy denials", ["action"])
UNKNOWN_OUTCOMES = Counter("coord_unknown_outcomes_total", "Actions with unknown outcome", ["action"])
HTTP_LATENCY = Histogram("coord_http_request_seconds", "HTTP latency", ["route"])


def new_correlation_id() -> str:
    cid = str(uuid.uuid4())
    _correlation.set(cid)
    return cid


def set_correlation_id(cid: str) -> None:
    _correlation.set(cid)


def current_correlation_id() -> str:
    return _correlation.get() or ""


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": current_correlation_id(),
        }
        for key in ("trace_id", "workflow_id", "agent_name", "tool_name", "outcome", "route", "status_code"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)[-1500:]
        return json.dumps(redact(payload), default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())


def build_tracer_provider(settings, exporter=None):
    """Build a TracerProvider for FEATURE_OTEL_EXPORTER. Tests pass an in-memory exporter; production uses OTLP/HTTP
    from OTEL_EXPORTER_OTLP_ENDPOINT. The OTLP exporter is imported lazily so the flag-off path needs no extra package."""
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": "healthcare-coordination-api"}))
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    else:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/") + "/v1/traces"
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    return provider


def configure_otel_if_enabled(settings) -> bool:
    """Install the global tracer provider only when FEATURE_OTEL_EXPORTER is on. Returns True if installed."""
    if not settings.features.otel_exporter:
        return False
    trace.set_tracer_provider(build_tracer_provider(settings))
    return True
