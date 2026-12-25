"""FEATURE_OIDC_JWKS: RS256 validation against a mocked JWKS. Keys are generated locally per test module;
no identity provider is contacted."""

import json
import time
import uuid

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core import oidc
from app.core.config import DEV_ISSUER, Settings
from app.core.errors import AppError
from app.core.features import load_feature_flags
from app.core.security import decode_token

ISSUER = "https://login.synthetic.example/tenant"
AUDIENCE = "healthcare-coordination-api"
JWKS_URL = "https://login.synthetic.example/tenant/discovery/keys"

_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwk(private_key, kid: str) -> dict:
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": kid, "use": "sig", "alg": "RS256"})
    return jwk


def _jwks_transport(keys: list[dict], status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL(JWKS_URL)
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, json={"keys": keys})

    return httpx.MockTransport(handler)


@pytest.fixture
def settings() -> Settings:
    return Settings(
        features=load_feature_flags({"FEATURE_OIDC_JWKS": "true"}),
        oidc_issuer=ISSUER, oidc_audience=AUDIENCE, oidc_jwks_url=JWKS_URL, dev_issuer_enabled=False,
    )


@pytest.fixture(autouse=True)
def reset_transport():
    yield
    oidc.set_jwks_transport(None)


def _token(private_key=_key, kid="kid-1", alg="RS256", **overrides) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER, "aud": AUDIENCE, "sub": "user-ed-coordinator-01", "tid": "tenant-demo-a",
        "role": "ed_coordinator", "iat": now, "exp": now + 300, "jti": str(uuid.uuid4()),
    }
    claims.update(overrides)
    return jwt.encode(claims, private_key, algorithm=alg, headers={"kid": kid})


def test_valid_rs256_token_maps_role_to_scopes(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    principal = decode_token(settings, _token())
    assert principal.subject == "user-ed-coordinator-01"
    assert principal.tenant_id == "tenant-demo-a"
    assert principal.role == "ed_coordinator"
    assert "actions:execute" in principal.scopes
    assert principal.issuer == ISSUER


def test_expired_token_refused(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    with pytest.raises(AppError) as err:
        decode_token(settings, _token(exp=int(time.time()) - 3600))
    assert err.value.status == 401


def test_wrong_audience_refused(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    with pytest.raises(AppError):
        decode_token(settings, _token(aud="some-other-api"))


def test_wrong_issuer_refused(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    with pytest.raises(AppError):
        decode_token(settings, _token(iss="https://evil.example"))


def test_signature_from_unknown_key_refused(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    with pytest.raises(AppError):
        decode_token(settings, _token(private_key=_other_key, kid="kid-1"))


def test_unknown_kid_refused_after_refresh(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    with pytest.raises(AppError):
        decode_token(settings, _token(kid="kid-unknown"))


def test_hs256_token_refused_when_oidc_on(settings):
    """Algorithm confusion guard: an HS256 token signed with the demo secret must never be accepted."""
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    forged = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "tid": "t", "role": "ed_coordinator",
                         "exp": int(time.time()) + 300}, "dev-only-change-me-0000000000000000000000",
                        algorithm="HS256", headers={"kid": "kid-1"})
    with pytest.raises(AppError):
        decode_token(settings, forged)


def test_dev_issuer_token_refused_when_oidc_on(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    from app.core.security import issue_dev_token

    dev_settings = Settings(dev_issuer_enabled=True, jwt_secret="dev-only-change-me-0000000000000000000000")
    dev_token = issue_dev_token(dev_settings, role="ed_coordinator")
    with pytest.raises(AppError):
        decode_token(settings, dev_token)
    assert DEV_ISSUER not in ISSUER


def test_unsupported_header_alg_refused(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    token = jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "tid": "t", "role": "ed_coordinator",
                        "exp": int(time.time()) + 300, "iat": int(time.time())}, None, algorithm="none")
    with pytest.raises(AppError):
        decode_token(settings, token)


def test_unknown_role_refused(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    with pytest.raises(AppError) as err:
        decode_token(settings, _token(role="superadmin"))
    assert err.value.status == 403


def test_jwks_unavailable_returns_503(settings):
    oidc.set_jwks_transport(_jwks_transport([], status=500))
    with pytest.raises(AppError) as err:
        decode_token(settings, _token())
    assert err.value.status == 503


def test_key_rotation_refreshes_cache_once(settings):
    oidc.set_jwks_transport(_jwks_transport([_jwk(_key, "kid-1")]))
    decode_token(settings, _token())
    # The provider rotates: new kid appears. Cache refresh picks it up without a restart.
    oidc.set_jwks_transport(_jwks_transport([_jwk(_other_key, "kid-2")]))
    principal = decode_token(settings, _token(private_key=_other_key, kid="kid-2"))
    assert principal.role == "ed_coordinator"


def test_flag_off_keeps_dev_path(monkeypatch):
    """OFF: the existing HS256 demo path is unchanged and no JWKS is fetched."""
    from app.core.security import issue_dev_token

    off = Settings(dev_issuer_enabled=True, jwt_secret="dev-only-change-me-0000000000000000000000")
    oidc.set_jwks_transport(httpx.MockTransport(lambda r: (_ for _ in ()).throw(AssertionError("no fetch"))))
    token = issue_dev_token(off, role="ed_coordinator")
    assert decode_token(off, token).issuer == DEV_ISSUER
