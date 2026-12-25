"""Feature flags (OFF and ON for each flag) and production startup guards. No network, no database."""

import pytest

from app.core.config import ConfigurationError, Settings
from app.core.features import FeatureFlagError, FeatureFlags, load_feature_flags

STRONG_SECRET = "s" * 40
OIDC_ENV = {
    "oidc_issuer": "https://login.synthetic.example/tenant",
    "oidc_audience": "healthcare-coordination-api",
    "oidc_jwks_url": "https://login.synthetic.example/tenant/discovery/keys",
}


def prod(features: dict[str, str] | None = None, **overrides) -> Settings:
    """Production settings that pass every guard unless a single field is overridden."""
    base = dict(
        app_env="production", dev_issuer_enabled=False, jwt_secret=STRONG_SECRET, seed_demo=False,
        features=load_feature_flags({"FEATURE_OIDC_JWKS": "true", **(features or {})}),
        **OIDC_ENV,
    )
    base.update(overrides)
    return Settings(**base)


def dev(features: dict[str, str] | None = None, **overrides) -> Settings:
    # Hermetic: explicit None for every external-account setting, so container env (Compose) cannot leak in.
    base = {
        "features": load_feature_flags(features or {}), "redis_url": None, "otel_exporter_otlp_endpoint": None,
        "oidc_issuer": None, "oidc_audience": None, "oidc_jwks_url": None,
        "azure_openai_endpoint": None, "azure_openai_api_key": None,
    }
    base.update(overrides)
    return Settings(**base)


# ---------- parsing ----------

def test_all_flags_default_off():
    flags = load_feature_flags({})
    assert flags == FeatureFlags()
    assert flags.enabled() == []


@pytest.mark.parametrize("raw", ["true", "TRUE", " True "])
def test_flag_accepts_true_case_insensitive(raw):
    assert load_feature_flags({"FEATURE_OTEL_EXPORTER": raw}).otel_exporter is True


@pytest.mark.parametrize("raw", ["", "yes", "1", "on", "enabled", "truee"])
def test_malformed_flag_value_fails_startup(raw):
    with pytest.raises(FeatureFlagError, match="FEATURE_OTEL_EXPORTER"):
        load_feature_flags({"FEATURE_OTEL_EXPORTER": raw})


def test_unknown_feature_flag_fails_startup():
    with pytest.raises(FeatureFlagError, match="FEATURE_NOT_A_THING"):
        load_feature_flags({"FEATURE_NOT_A_THING": "true"})


def test_every_known_flag_parses_on_and_off():
    from app.core.features import KNOWN_FLAGS

    for name in KNOWN_FLAGS:
        on = load_feature_flags({f"FEATURE_{name}": "true"})
        off = load_feature_flags({f"FEATURE_{name}": "false"})
        assert getattr(on, name.lower()) is True
        assert getattr(off, name.lower()) is False
        assert on.enabled() == [f"FEATURE_{name}"]


def test_env_example_lists_every_flag():
    from pathlib import Path

    from app.core.features import KNOWN_FLAGS

    env_example = Path(__file__).resolve().parents[3] / ".env.example"
    if not env_example.exists():
        pytest.skip("project root not mounted in this environment")
    text = env_example.read_text()
    for name in KNOWN_FLAGS:
        assert f"FEATURE_{name}=" in text, f"FEATURE_{name} missing from .env.example"


# ---------- development: OFF keeps current behaviour ----------

def test_dev_defaults_pass_validation():
    dev().validate_safety()


def test_dev_docs_and_metrics_exposed_by_default():
    s = dev()
    assert s.docs_enabled is True
    assert s.metrics_enabled is True


# ---------- production guards ----------

def test_production_with_defaults_is_refused_for_dev_issuer():
    with pytest.raises(ConfigurationError, match="DEV_ISSUER_ENABLED"):
        Settings(app_env="production", jwt_secret=STRONG_SECRET, seed_demo=False).validate_safety()


def test_production_refuses_dev_auth_mode_when_oidc_flag_off():
    with pytest.raises(ConfigurationError, match="AUTH_MODE=dev"):
        Settings(app_env="production", dev_issuer_enabled=False, jwt_secret=STRONG_SECRET,
                 seed_demo=False).validate_safety()


def test_production_accepts_strong_config_with_oidc():
    prod().validate_safety()


@pytest.mark.parametrize("secret", ["dev-only-change-me-0000000000000000000000", "short", "replace-with-a-32-plus-character-local-secret-xx"])
def test_production_refuses_default_short_or_placeholder_secret(secret):
    with pytest.raises(ConfigurationError, match="JWT_SECRET"):
        prod(jwt_secret=secret).validate_safety()


def test_production_refuses_demo_seeding():
    with pytest.raises(ConfigurationError, match="SEED_DEMO"):
        prod(seed_demo=True).validate_safety()


def test_production_refuses_dev_issuer_enabled():
    with pytest.raises(ConfigurationError, match="DEV_ISSUER_ENABLED"):
        prod(dev_issuer_enabled=True).validate_safety()


def test_production_docs_hidden_unless_flag_on():
    assert prod().docs_enabled is False
    assert prod({"FEATURE_PUBLIC_DOCS": "true"}).docs_enabled is True


def test_production_metrics_hidden_unless_flag_on():
    assert prod().metrics_enabled is False
    assert prod({"FEATURE_PUBLIC_METRICS": "true"}).metrics_enabled is True


# ---------- flag ON requires configuration (external account) ----------

def test_oidc_flag_on_requires_issuer_audience_and_jwks():
    with pytest.raises(ConfigurationError, match="OIDC_ISSUER, OIDC_AUDIENCE, OIDC_JWKS_URL"):
        dev({"FEATURE_OIDC_JWKS": "true"}).validate_safety()


def test_oidc_jwks_url_must_be_https_in_production():
    with pytest.raises(ConfigurationError, match="https"):
        prod(oidc_jwks_url="http://login.synthetic.example/keys").validate_safety()


def test_oidc_flag_off_needs_no_oidc_config():
    dev().validate_safety()


def test_azure_embeddings_flag_on_requires_endpoint_and_key():
    with pytest.raises(ConfigurationError, match="AZURE_OPENAI_ENDPOINT"):
        dev({"FEATURE_AZURE_OPENAI_EMBEDDINGS": "true"}).validate_safety()


def test_azure_chat_flag_on_requires_endpoint_and_key():
    with pytest.raises(ConfigurationError, match="AZURE_OPENAI_API_KEY"):
        dev({"FEATURE_AZURE_OPENAI_CHAT": "true"}, azure_openai_endpoint="https://x.openai.azure.com").validate_safety()


def test_azure_flags_on_with_config_pass():
    dev({"FEATURE_AZURE_OPENAI_EMBEDDINGS": "true", "FEATURE_AZURE_OPENAI_CHAT": "true"},
        azure_openai_endpoint="https://x.openai.azure.com", azure_openai_api_key="k").validate_safety()


def test_otel_flag_on_requires_endpoint():
    with pytest.raises(ConfigurationError, match="OTEL_EXPORTER_OTLP_ENDPOINT"):
        dev({"FEATURE_OTEL_EXPORTER": "true"}).validate_safety()


def test_otel_flag_on_with_endpoint_passes():
    dev({"FEATURE_OTEL_EXPORTER": "true"}, otel_exporter_otlp_endpoint="http://collector:4318").validate_safety()


def test_shared_rate_limit_flag_on_requires_redis_url():
    with pytest.raises(ConfigurationError, match="REDIS_URL"):
        dev({"FEATURE_SHARED_RATE_LIMIT": "true"}).validate_safety()


def test_shared_rate_limit_flag_on_with_redis_passes():
    dev({"FEATURE_SHARED_RATE_LIMIT": "true"}, redis_url="redis://redis:6379/0").validate_safety()


# ---------- database TLS ----------

def test_db_tls_flag_off_accepts_plain_url():
    dev(database_url="postgresql+asyncpg://coord:x@postgres:5432/coord").validate_safety()


@pytest.mark.parametrize("url", [
    "postgresql+psycopg://coord:x@db/coord?sslmode=require",
    "postgresql+asyncpg://coord:x@db/coord?ssl=require",
    "postgresql+psycopg://coord:x@db/coord?sslmode=verify-full",
])
def test_db_tls_flag_on_accepts_tls_modes(url):
    dev({"FEATURE_REQUIRE_DB_TLS": "true"}, database_url=url).validate_safety()


@pytest.mark.parametrize("url", [
    "postgresql+asyncpg://coord:x@db/coord",
    "postgresql+psycopg://coord:x@db/coord?sslmode=disable",
    "postgresql+psycopg://coord:x@db/coord?sslmode=prefer",
])
def test_db_tls_flag_on_refuses_plain_or_optional_tls(url):
    with pytest.raises(ConfigurationError, match="TLS"):
        dev({"FEATURE_REQUIRE_DB_TLS": "true"}, database_url=url).validate_safety()
