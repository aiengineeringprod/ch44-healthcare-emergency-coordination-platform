"""Runtime configuration. All secrets come from the environment; nothing is committed.

Feature flags (FEATURE_*) are parsed by app.core.features. validate_safety() is the single startup gate:
it refuses unsafe production configuration and any enabled flag that lacks the configuration it needs.
"""

from functools import lru_cache
from urllib.parse import parse_qs, urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.features import FeatureFlags, load_feature_flags

DEV_ISSUER = "https://dev-issuer.synthetic.local"
DEFAULT_DEV_SECRET = "dev-only-change-me-0000000000000000000000"
PLACEHOLDER_SECRET_MARKERS = ("change-me", "replace-with", "example", "placeholder")
TLS_MODES = {"require", "verify-ca", "verify-full"}


class ConfigurationError(RuntimeError):
    """Startup refusal: the configuration is unsafe or incomplete for the enabled flags."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://coord:coord-local-only@localhost:5544/coord"
    jwt_secret: str = DEFAULT_DEV_SECRET
    jwt_audience: str = "healthcare-coordination-api"
    dev_issuer_enabled: bool = True
    token_ttl_minutes: int = 60
    approval_ttl_minutes: int = 30
    break_glass_max_minutes: int = 30
    action_timeout_seconds: float = Field(default=2.0, gt=0)
    graph_node_timeout_seconds: float = Field(default=5.0, gt=0)
    rate_limit_per_minute: int = 300
    sandbox_fault_mode: str = "none"  # none | timeout_before_write | timeout_after_write
    embedding_provider: str = "hashing"  # hashing | azure_openai
    embedding_dimensions: int = 384
    llm_provider: str = "fake"  # fake | azure_openai
    azure_openai_endpoint: str | None = None
    azure_openai_api_key: str | None = None
    azure_openai_embedding_deployment: str = "text-embedding-3-small"
    azure_openai_chat_deployment: str = "gpt-4o-mini"
    azure_openai_api_version: str = "2024-10-21"
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    oidc_jwks_url: str | None = None
    oidc_leeway_seconds: int = 30
    otel_exporter_otlp_endpoint: str | None = None
    redis_url: str | None = None
    seed_demo: bool = True
    stale_after_minutes: int = 30
    log_level: str = "INFO"
    otel_enabled: bool = False
    features: FeatureFlags = Field(default_factory=load_feature_flags)

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def docs_enabled(self) -> bool:
        """/docs, /redoc and /openapi.json. Always on outside production; in production only with FEATURE_PUBLIC_DOCS."""
        return (not self.is_production) or self.features.public_docs

    @property
    def metrics_enabled(self) -> bool:
        """/metrics. Always on outside production; in production only with FEATURE_PUBLIC_METRICS."""
        return (not self.is_production) or self.features.public_metrics

    @property
    def azure_openai_configured(self) -> bool:
        return bool(self.azure_openai_endpoint and self.azure_openai_api_key)

    def database_has_tls(self) -> bool:
        parts = urlsplit(self.database_url)
        query = parse_qs(parts.query)
        sslmode = (query.get("sslmode") or query.get("ssl") or [""])[0].lower()
        return sslmode in TLS_MODES or sslmode == "true"

    def validate_safety(self) -> None:
        """Refuse unsafe production configuration and enabled flags without their configuration."""
        f = self.features
        if self.is_production:
            if self.dev_issuer_enabled:
                raise ConfigurationError("DEV_ISSUER_ENABLED must be false when APP_ENV=production")
            if not f.oidc_jwks:
                raise ConfigurationError(
                    "AUTH_MODE=dev is not permitted when APP_ENV=production; set FEATURE_OIDC_JWKS=true"
                )
            if self.jwt_secret == DEFAULT_DEV_SECRET or len(self.jwt_secret) < 32 or any(
                marker in self.jwt_secret.lower() for marker in PLACEHOLDER_SECRET_MARKERS
            ):
                raise ConfigurationError("JWT_SECRET must be set to a strong secret in production")
            if self.seed_demo:
                raise ConfigurationError("SEED_DEMO must be false when APP_ENV=production")
        if f.oidc_jwks:
            missing = [n for n, v in (("OIDC_ISSUER", self.oidc_issuer), ("OIDC_AUDIENCE", self.oidc_audience),
                                      ("OIDC_JWKS_URL", self.oidc_jwks_url)) if not v]
            if missing:
                raise ConfigurationError(f"FEATURE_OIDC_JWKS requires {', '.join(missing)}")
            if self.is_production and not self.oidc_jwks_url.startswith("https://"):
                raise ConfigurationError("OIDC_JWKS_URL must use https in production")
        if (f.azure_openai_embeddings or f.azure_openai_chat) and not self.azure_openai_configured:
            raise ConfigurationError("FEATURE_AZURE_OPENAI_* requires AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY")
        if f.shared_rate_limit and not self.redis_url:
            raise ConfigurationError("FEATURE_SHARED_RATE_LIMIT requires REDIS_URL")
        if f.otel_exporter and not self.otel_exporter_otlp_endpoint:
            raise ConfigurationError("FEATURE_OTEL_EXPORTER requires OTEL_EXPORTER_OTLP_ENDPOINT")
        if f.require_db_tls and not self.database_has_tls():
            raise ConfigurationError(
                "FEATURE_REQUIRE_DB_TLS is on but DATABASE_URL has no TLS setting (sslmode=require|verify-ca|verify-full)"
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
