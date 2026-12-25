"""Loads the deterministic synthetic dataset. Used by the demo seeder and by tests."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).with_name("synthetic_surge.json")


@lru_cache
def load_fixture() -> dict[str, Any]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
