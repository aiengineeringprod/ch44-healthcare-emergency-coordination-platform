"""Central feature flags. Every disabled or simulated capability is an explicit flag.

Flags are read from environment variables named FEATURE_<NAME>. All flags default to OFF.
Accepted values are exactly "true" or "false" (case-insensitive). Any other value, and any
unknown FEATURE_* variable, fails startup. See docs/feature-flags.md.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

KNOWN_FLAGS: tuple[str, ...] = (
    "OIDC_JWKS",
    "AZURE_OPENAI_EMBEDDINGS",
    "AZURE_OPENAI_CHAT",
    "OTEL_EXPORTER",
    "REQUIRE_DB_TLS",
    "PUBLIC_DOCS",
    "PUBLIC_METRICS",
    "SHARED_RATE_LIMIT",
)


class FeatureFlagError(RuntimeError):
    """Raised at startup for malformed or unknown feature flag configuration."""


@dataclass(frozen=True)
class FeatureFlags:
    oidc_jwks: bool = False
    azure_openai_embeddings: bool = False
    azure_openai_chat: bool = False
    otel_exporter: bool = False
    require_db_tls: bool = False
    public_docs: bool = False
    public_metrics: bool = False
    shared_rate_limit: bool = False

    def enabled(self) -> list[str]:
        return [f"FEATURE_{name}" for name in KNOWN_FLAGS if getattr(self, name.lower())]


def _parse_bool(name: str, raw: str) -> bool:
    value = raw.strip().lower()
    if value == "true":
        return True
    if value == "false":
        return False
    raise FeatureFlagError(f"FEATURE_{name} must be 'true' or 'false', got {raw!r}")


def load_feature_flags(environ: Mapping[str, str] | None = None) -> FeatureFlags:
    """Parse FEATURE_* variables. Unknown FEATURE_* names and malformed values raise FeatureFlagError."""
    env = os.environ if environ is None else environ
    unknown = sorted(k for k in env if k.startswith("FEATURE_") and k[len("FEATURE_"):] not in KNOWN_FLAGS)
    if unknown:
        raise FeatureFlagError(f"Unknown feature flag(s): {', '.join(unknown)}")
    values = {
        name.lower(): _parse_bool(name, env[f"FEATURE_{name}"]) if f"FEATURE_{name}" in env else False
        for name in KNOWN_FLAGS
    }
    return FeatureFlags(**values)
