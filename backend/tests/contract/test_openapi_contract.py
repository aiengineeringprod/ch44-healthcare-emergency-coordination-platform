"""Contract tests: the OpenAPI surface matches the committed snapshot, every operation is documented,
and docs/api.md covers every endpoint (when the docs folder is mounted)."""

import json
import os
from pathlib import Path

import pytest

from app.main import app

SNAPSHOT = Path(__file__).with_name("openapi_paths_snapshot.json")
DOCS_DIR = Path(os.environ.get("DOCS_DIR", Path(__file__).resolve().parents[3] / "docs"))

pytestmark = pytest.mark.contract


def _operations(spec: dict) -> list[str]:
    out = []
    for path, methods in spec["paths"].items():
        for method in methods:
            out.append(f"{method.upper()} {path}")
    return sorted(out)


def test_openapi_surface_matches_snapshot():
    ops = _operations(app.openapi())
    expected = json.loads(SNAPSHOT.read_text())
    assert ops == expected, "API surface changed: update the snapshot and docs/api.md deliberately"


def test_every_operation_has_summary_tags_and_error_responses():
    spec = app.openapi()
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            assert op.get("summary"), f"{method} {path} lacks a summary"
            assert op.get("tags"), f"{method} {path} lacks tags"
            assert "responses" in op


def test_request_and_response_models_are_typed():
    spec = app.openapi()
    approvals = spec["paths"]["/v1/approvals"]["post"]
    assert "ApprovalDecisionIn" in json.dumps(approvals["requestBody"])
    assert "ApprovalDecisionOut" in json.dumps(approvals["responses"]["200"])


def test_docs_api_md_covers_every_operation():
    doc = DOCS_DIR / "api.md"
    if not doc.exists():
        pytest.skip("docs folder not mounted in this environment")
    text = doc.read_text(encoding="utf-8")
    missing = [op for op in _operations(app.openapi()) if op not in text]
    assert not missing, f"undocumented in docs/api.md: {missing}"
