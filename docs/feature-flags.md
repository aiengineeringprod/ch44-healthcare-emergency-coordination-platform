# Feature flags

Synthetic data only. Coordination support only; not clinical decision-making. Flags do not make the platform
production ready (see [production-readiness.md](production-readiness.md)).

## How flags work

- Every flag is an environment variable named `FEATURE_<NAME>`. Accepted values are exactly `true` or `false`
  (case-insensitive).
- **All flags default to OFF.** With every flag OFF, behaviour is the same as the phase 1 build.
- A malformed value (for example `yes`, `1`, or an empty string) fails startup. So does an unknown `FEATURE_*` name.
  The parser lives in `backend/app/core/features.py`.
- `backend/app/core/config.py: Settings.validate_safety()` runs at startup. It refuses unsafe production configuration,
  and it refuses any flag that is ON without the configuration it needs (an external account, an endpoint, or a TLS
  setting).
- Each flag has unit tests for OFF (current behaviour) and ON (new path, with a mock or fake transport, never a live
  call). Tests are in `backend/tests/unit/test_features_and_guards.py`, `test_oidc_jwks.py`,
  `test_flagged_adapters.py` and `backend/tests/security/test_production_exposure.py`.

## Flags

| Flag | Default | What it enables | What it requires when ON | Still unverified when ON |
|---|---|---|---|---|
| `FEATURE_OIDC_JWKS` | `false` | Validates bearer tokens as RS256 JWTs against a JWKS URL. Checks issuer, audience, expiry, `kid`, and the algorithm allowlist (RS256 only, so `none` and HS256 are rejected). Role claim maps to scopes in code. The dev issuer is refused. | `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` (https in production). | A real identity provider. The tests use locally generated RSA keys and a mocked JWKS response. Claim names (`tid`, `role`) must match the real provider's configuration. |
| `FEATURE_AZURE_OPENAI_EMBEDDINGS` | `false` | Uses the Azure OpenAI embedding adapter (`text-embedding-3-small`, 384 dimensions) for ingestion and knowledge search. | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`. | Live calls, quota, latency, retrieval quality. The adapter is tested with a mock transport only. |
| `FEATURE_AZURE_OPENAI_CHAT` | `false` | Uses the Azure OpenAI chat adapter behind the LLM interface (situation summaries). Output is text only and never authorises an action. | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`. | Live calls and output quality. Tested with a mock transport only. |
| `FEATURE_OTEL_EXPORTER` | `false` | Installs an OpenTelemetry tracer provider with an OTLP/HTTP span exporter (batch processor). Spans are tested with an in-memory exporter. | `OTEL_EXPORTER_OTLP_ENDPOINT`. | A real collector, sampling policy, and trace retention. |
| `FEATURE_REQUIRE_DB_TLS` | `false` | Refuses startup unless `DATABASE_URL` sets TLS (`sslmode=require`, `verify-ca`, `verify-full`, or `ssl=require`). | A TLS-enabled `DATABASE_URL`. | Whether the server presents a valid certificate. `require` does not verify the chain; use `verify-full` in real use. |
| `FEATURE_PUBLIC_DOCS` | `false` | In production only: keeps `/docs`, `/redoc` and `/openapi.json` available. Outside production these are always on. | Nothing. | Exposure review. Enabling it publishes the full API surface. |
| `FEATURE_PUBLIC_METRICS` | `false` | In production only: keeps `/metrics` available. Outside production it is always on. | Nothing. | Exposure review. Metrics are unauthenticated when enabled. |
| `FEATURE_SHARED_RATE_LIMIT` | `false` | Replaces the in-process rate-limit window with a Redis `INCR` store shared by all API replicas. Redis is used only behind this flag. | `REDIS_URL`, and the optional Compose service (`docker compose --profile shared-rate-limit up -d`). | Multi-replica behaviour under load. The tests use an in-memory fake Redis client; no live Redis was run. |

## Production guards (not flags, always enforced when `APP_ENV=production`)

Startup is refused when any of these hold:

- `DEV_ISSUER_ENABLED=true`
- `FEATURE_OIDC_JWKS` is off (this is the `AUTH_MODE=dev` refusal: production has no demo auth path)
- `JWT_SECRET` is the default, shorter than 32 characters, or contains a placeholder marker
- `SEED_DEMO=true`
- `OIDC_JWKS_URL` is not https

## Flags deliberately not added

- `FEATURE_RLS` (PostgreSQL row-level security) and `FEATURE_LANGGRAPH_CHECKPOINTS` are not implemented in this
  phase. See the remaining-risks section of [build-log.md](build-log.md).
- `FEATURE_ONE_CLICK_EXECUTE` and the LangGraph checkpointer belong to other chapters' projects and are not applicable here.
