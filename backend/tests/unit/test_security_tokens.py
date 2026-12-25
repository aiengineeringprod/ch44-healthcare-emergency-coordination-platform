from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import DEFAULT_DEV_SECRET, DEV_ISSUER, Settings
from app.core.errors import AppError
from app.core.features import load_feature_flags
from app.core.security import decode_token, issue_dev_token, scopes_for_role


def settings(**kw) -> Settings:
    base = {"app_env": "development", "jwt_secret": "x" * 40, "dev_issuer_enabled": True, "seed_demo": True}
    base.update(kw)
    return Settings(**base)


def test_dev_token_round_trip_and_scopes():
    s = settings()
    token = issue_dev_token(s, role="bed_manager")
    principal = decode_token(s, token)
    assert principal.role == "bed_manager" and principal.has("approvals:decide")
    assert principal.scopes == scopes_for_role("bed_manager")


def test_expired_token_rejected():
    s = settings()
    past = datetime.now(UTC) - timedelta(hours=5)
    token = issue_dev_token(s, role="ed_coordinator", now=past)
    with pytest.raises(AppError) as exc:
        decode_token(s, token)
    assert exc.value.status == 401


def test_wrong_signature_rejected():
    s = settings()
    token = issue_dev_token(s, role="ed_coordinator")
    with pytest.raises(AppError):
        decode_token(settings(jwt_secret="y" * 40), token)


def test_wrong_audience_rejected():
    s = settings()
    claims = {"iss": DEV_ISSUER, "aud": "other", "sub": "u", "tid": "t", "role": "ed_coordinator",
              "exp": int((datetime.now(UTC) + timedelta(minutes=5)).timestamp())}
    with pytest.raises(AppError):
        decode_token(s, jwt.encode(claims, s.jwt_secret, algorithm="HS256"))


def test_dev_issuer_refused_in_production_tokens():
    prod = settings(app_env="production", dev_issuer_enabled=True)
    token = issue_dev_token(settings(), role="ed_coordinator")
    with pytest.raises(AppError) as exc:
        decode_token(prod, token)
    assert exc.value.code == "DEV_ISSUER_REFUSED"


def test_dev_token_issuance_disabled_when_flag_off():
    with pytest.raises(AppError) as exc:
        issue_dev_token(settings(dev_issuer_enabled=False), role="ed_coordinator")
    assert exc.value.status == 403


def test_production_refuses_unsafe_configuration():
    with pytest.raises(RuntimeError):
        settings(app_env="production", dev_issuer_enabled=True, jwt_secret="x" * 40, seed_demo=False).validate_safety()
    with pytest.raises(RuntimeError):
        settings(app_env="production", dev_issuer_enabled=False, jwt_secret=DEFAULT_DEV_SECRET, seed_demo=False).validate_safety()
    # Phase 2: production requires OIDC (AUTH_MODE=dev is refused). A strong secret alone is no longer enough.
    with pytest.raises(RuntimeError):
        settings(app_env="production", dev_issuer_enabled=False, jwt_secret="z" * 40, seed_demo=False).validate_safety()
    settings(
        app_env="production", dev_issuer_enabled=False, jwt_secret="z" * 40, seed_demo=False,
        features=load_feature_flags({"FEATURE_OIDC_JWKS": "true"}),
        oidc_issuer="https://login.synthetic.example/tenant",
        oidc_audience="healthcare-coordination-api",
        oidc_jwks_url="https://login.synthetic.example/keys",
    ).validate_safety()


def test_unknown_role_has_no_scopes():
    with pytest.raises(AppError):
        scopes_for_role("super_admin")
