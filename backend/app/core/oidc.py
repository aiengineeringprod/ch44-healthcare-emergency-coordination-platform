"""OIDC/JWT validation against a JWKS endpoint (FEATURE_OIDC_JWKS).

Only RS256 is accepted. The key is selected by `kid`; issuer, audience, expiry and not-before are checked.
A `kid` that is not in the cached key set triggers one refresh (key rotation). The JWKS fetch uses an
injectable httpx transport so tests never contact a live identity provider.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import httpx
import jwt

from app.core.config import Settings
from app.core.errors import AppError

JWKS_CACHE_SECONDS = 300
ALLOWED_ALGORITHMS = ["RS256"]


@dataclass
class _JwksCache:
    url: str
    fetched_at: float = 0.0
    keys: dict[str, dict] = field(default_factory=dict)


_cache: dict[str, _JwksCache] = {}
_transport: httpx.BaseTransport | None = None


def set_jwks_transport(transport: httpx.BaseTransport | None) -> None:
    """Test hook: route JWKS fetches through a mock transport. Clears the key cache."""
    global _transport
    _transport = transport
    _cache.clear()


def _fetch_keys(url: str) -> dict[str, dict]:
    try:
        with httpx.Client(transport=_transport, timeout=5.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            body = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise AppError(503, "JWKS_UNAVAILABLE", "Identity provider unavailable",
                       "The signing keys could not be retrieved.") from exc
    keys = {}
    for jwk in body.get("keys", []):
        if jwk.get("kty") == "RSA" and jwk.get("kid"):
            keys[jwk["kid"]] = jwk
    return keys


def _key_for(settings: Settings, kid: str) -> dict:
    url = settings.oidc_jwks_url or ""
    entry = _cache.get(url) or _JwksCache(url=url)
    _cache[url] = entry
    stale = time.time() - entry.fetched_at > JWKS_CACHE_SECONDS
    if stale or kid not in entry.keys:
        entry.keys = _fetch_keys(url)
        entry.fetched_at = time.time()
    if kid not in entry.keys:
        raise AppError(401, "INVALID_TOKEN", "Unauthorized", "The bearer token is invalid or expired.")
    return entry.keys[kid]


def verify_oidc_token(settings: Settings, token: str) -> dict:
    """Return the verified claims. Raises AppError(401) for any invalid token."""
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise AppError(401, "INVALID_TOKEN", "Unauthorized", "The bearer token is invalid or expired.") from exc
    if header.get("alg") not in ALLOWED_ALGORITHMS or not header.get("kid"):
        raise AppError(401, "INVALID_TOKEN", "Unauthorized", "Unsupported token header.")
    jwk = _key_for(settings, header["kid"])
    try:
        public_key = jwt.PyJWK(jwk, algorithm="RS256").key
        return jwt.decode(
            token,
            public_key,
            algorithms=ALLOWED_ALGORITHMS,
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            leeway=settings.oidc_leeway_seconds,
            options={"require": ["exp", "iss", "aud", "sub", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise AppError(401, "INVALID_TOKEN", "Unauthorized", "The bearer token is invalid or expired.") from exc
