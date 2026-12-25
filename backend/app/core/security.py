"""Authentication (JWT validation), role-to-scope mapping and request principals.

Demo tokens come from a clearly labelled dev issuer that is refused when APP_ENV=production.
Scopes are derived from roles in code; prompts never grant authority.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, Header

from app.core.config import DEV_ISSUER, Settings, get_settings
from app.core.errors import AppError

DEMO_TENANT = "tenant-demo-a"
OTHER_TENANT = "tenant-demo-b"

ROLE_SCOPES: dict[str, frozenset[str]] = {
    "ed_coordinator": frozenset({
        "operations:read", "resources:read", "coordination:propose", "transfers:draft", "transfers:read",
        "actions:execute", "incidents:read", "knowledge:read", "ingestion:read",
    }),
    "bed_manager": frozenset({
        "operations:read", "resources:read", "coordination:propose", "approvals:decide",
        "actions:execute", "incidents:read", "knowledge:read", "ingestion:read",
    }),
    "nursing_shift_coordinator": frozenset({
        "operations:read", "resources:read", "coordination:propose", "incidents:read",
        "knowledge:read", "ingestion:read",
    }),
    "incident_commander": frozenset({
        "operations:read", "resources:read", "coordination:propose", "approvals:decide",
        "actions:execute", "incidents:read", "audit:read", "knowledge:read", "ingestion:read",
        "ingestion:write",
    }),
    "transfer_coordinator": frozenset({
        "operations:read", "resources:read", "coordination:propose", "transfers:draft", "transfers:read",
        "actions:execute", "incidents:read", "knowledge:read", "ingestion:read",
    }),
    "clinician_approver": frozenset({
        "operations:read", "approvals:decide", "approvals:read", "transfers:read", "incidents:read",
        "knowledge:read",
    }),
    "governance_auditor": frozenset({
        "operations:read", "approvals:read", "audit:read", "incidents:read", "knowledge:read",
    }),
    "mcp_service": frozenset({
        "operations:read", "resources:read", "incidents:read", "coordination:propose",
        "actions:execute", "knowledge:read",
    }),
}

DEMO_SUBJECTS: dict[str, str] = {
    "ed_coordinator": "user-ed-coordinator-01",
    "bed_manager": "user-bed-manager-01",
    "nursing_shift_coordinator": "user-nursing-shift-01",
    "incident_commander": "user-incident-commander-01",
    "transfer_coordinator": "user-transfer-coordinator-01",
    "clinician_approver": "user-clinician-approver-01",
    "governance_auditor": "user-governance-auditor-01",
    "mcp_service": "svc-mcp-coordination",
}

# Operations that expose minimum-necessary encounter references need this scope.
BREAK_GLASS_SCOPE = "encounters:read"


@dataclass(frozen=True)
class Principal:
    subject: str
    tenant_id: str
    role: str
    scopes: frozenset[str] = field(default_factory=frozenset)
    issuer: str = DEV_ISSUER

    def has(self, scope: str) -> bool:
        return scope in self.scopes

    def require(self, scope: str) -> None:
        if scope not in self.scopes:
            raise AppError(403, "FORBIDDEN", "Forbidden", f"Missing scope '{scope}' for role '{self.role}'.")


def scopes_for_role(role: str) -> frozenset[str]:
    if role not in ROLE_SCOPES:
        raise AppError(422, "UNKNOWN_ROLE", "Unknown role", f"Role '{role}' is not defined.")
    return ROLE_SCOPES[role]


def issue_dev_token(
    settings: Settings,
    *,
    role: str,
    tenant_id: str = DEMO_TENANT,
    subject: str | None = None,
    now: datetime | None = None,
) -> str:
    """Issue a demo token from the labelled dev issuer. Refused outside development."""
    if not settings.dev_issuer_enabled:
        raise AppError(403, "DEV_ISSUER_DISABLED", "Dev issuer disabled", "Demo tokens are disabled in this environment.")
    issued = now or datetime.now(UTC)
    claims = {
        "iss": DEV_ISSUER,
        "aud": settings.jwt_audience,
        "sub": subject or DEMO_SUBJECTS.get(role, f"user-{role}"),
        "tid": tenant_id,
        "role": role,
        "scopes": sorted(scopes_for_role(role)),
        "iat": int(issued.timestamp()),
        "exp": int((issued + timedelta(minutes=settings.token_ttl_minutes)).timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def decode_token(settings: Settings, token: str) -> Principal:
    if settings.features.oidc_jwks:
        return _principal_from_oidc(settings, token)
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            audience=settings.jwt_audience,
            options={"require": ["exp", "iss", "sub", "tid", "role"]},
        )
    except jwt.PyJWTError as exc:
        raise AppError(401, "INVALID_TOKEN", "Unauthorized", "The bearer token is invalid or expired.") from exc
    issuer = claims.get("iss")
    if issuer == DEV_ISSUER and (settings.is_production or not settings.dev_issuer_enabled):
        raise AppError(401, "DEV_ISSUER_REFUSED", "Unauthorized", "The demo issuer is not accepted here.")
    if issuer != DEV_ISSUER:
        raise AppError(401, "UNTRUSTED_ISSUER", "Unauthorized", "Token issuer is not trusted.")
    role = claims["role"]
    scopes = scopes_for_role(role)
    return Principal(subject=claims["sub"], tenant_id=claims["tid"], role=role, scopes=scopes, issuer=issuer)


def _principal_from_oidc(settings: Settings, token: str) -> Principal:
    """FEATURE_OIDC_JWKS path: RS256 validated against the JWKS. Role claim maps to scopes in code."""
    from app.core.oidc import verify_oidc_token

    claims = verify_oidc_token(settings, token)
    role = claims.get("role")
    if role not in ROLE_SCOPES or not claims.get("tid"):
        raise AppError(403, "FORBIDDEN", "Forbidden", "The token does not carry a known role and tenant.")
    return Principal(subject=claims["sub"], tenant_id=claims["tid"], role=role,
                     scopes=ROLE_SCOPES[role], issuer=claims["iss"])


def get_principal(authorization: str | None = Header(default=None)) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppError(401, "UNAUTHENTICATED", "Unauthorized", "A bearer token is required.")
    return decode_token(get_settings(), authorization.split(" ", 1)[1].strip())


CurrentPrincipal = Depends(get_principal)
