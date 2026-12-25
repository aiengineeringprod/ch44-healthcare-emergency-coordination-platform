# Production readiness checklist

**Status of this project: NOT production ready.** Every row below is either a local control with evidence, a flag that
is OFF by default, or something that cannot be verified in this environment. Passing tests on one developer machine
does not establish production readiness, and this project has no clinical validation. Synthetic data only.
Coordination support, never clinical decision-making.

Status legend: **Done** = implemented and tested locally. **Flagged OFF** = implemented behind a feature flag that is
off by default and tested both ways. **Not verifiable here** = needs an external account, a real environment, or a
review this environment cannot perform.

| Item | Status | Evidence (test, command or file) | What remains in a real environment |
|---|---|---|---|
| Startup refuses dev issuer in production | Done | `tests/unit/test_security_tokens.py::test_production_refuses_unsafe_configuration`; live run of `validate_safety()` under `APP_ENV=production` refused | None for this control. |
| Startup refuses default, short or placeholder JWT secret in production | Done | `tests/unit/test_features_and_guards.py::test_production_refuses_default_short_or_placeholder_secret` | Secret must come from Key Vault (see Azure rows). |
| Startup refuses `SEED_DEMO=true` in production | Done | `test_production_refuses_demo_seeding` | None. |
| Startup refuses `AUTH_MODE=dev` in production (production requires OIDC) | Done | `test_production_refuses_dev_auth_mode_when_oidc_flag_off`; live refusal, exit 1 | Requires a real identity provider configuration. |
| OIDC/JWKS validation (RS256, issuer, audience, expiry, `kid`, algorithm allowlist) | Flagged OFF | `tests/unit/test_oidc_jwks.py` (13 tests, locally generated RSA keys, mocked JWKS); `FEATURE_OIDC_JWKS` | Validate against the real tenant's JWKS, claim names, key rotation timing, and token lifetimes. |
| Refuses unknown or malformed `FEATURE_*` values | Done | `test_malformed_flag_value_fails_startup`, `test_unknown_feature_flag_fails_startup`; live runs exit 1 | None. |
| Feature flags documented with default, enables, requires, unverified | Done | `docs/feature-flags.md`; `.env.example`; README Configuration | Keep the table current when flags change. |
| Azure OpenAI embeddings adapter behind a flag | Flagged OFF | `FEATURE_AZURE_OPENAI_EMBEDDINGS`; `tests/unit/test_flagged_adapters.py` (mock transport) | Live call, quota, retrieval quality on real text. |
| Azure OpenAI chat adapter behind a flag | Flagged OFF | `FEATURE_AZURE_OPENAI_CHAT`; `test_flagged_adapters.py` (mock transport) | Live call and output quality. Output is never authority. |
| OpenTelemetry OTLP exporter behind a flag | Flagged OFF | `FEATURE_OTEL_EXPORTER`; `test_otel_spans_reach_in_memory_exporter` (in-memory exporter) | Real collector, sampling, retention. |
| Database TLS enforced at startup | Flagged OFF | `FEATURE_REQUIRE_DB_TLS`; `test_db_tls_flag_on_*`; live refusal with a plain URL | Use `verify-full` with a CA bundle. `require` does not verify the chain. |
| Shared rate limit across replicas (Redis) | Flagged OFF | `FEATURE_SHARED_RATE_LIMIT`; `test_shared_store_is_shared_across_instances` (fake Redis client); Compose profile `shared-rate-limit` | No live Redis run. Needs a managed Redis with TLS and auth in production. |
| `/metrics` disabled in production unless flagged | Done | `tests/security/test_production_exposure.py::test_metrics_404_in_production_by_default` | Decide whether metrics are scraped on a private network. |
| `/docs`, `/redoc`, `/openapi.json` disabled in production unless flagged | Done | `test_production_app_has_no_docs_routes` (fresh interpreter, real app import) | Decide whether the API surface may be public. |
| Clinical scope guard second (rule-based) layer | Done | `tests/unit/test_clinical_layers.py`; measured confusion matrices in `tests/eval/test_clinical_scope_eval.py` and `docs/test-report.md` | Heuristic only. Measured on 30 synthetic prompts: recall 0.80, false-positive rate 0.27. Not clinical validation. Needs clinical safety review. |
| Audit chain safe under concurrent writes | Done (bug fixed in phase 2) | `tests/integration/test_audit_concurrency.py` (25 concurrent appends, real PostgreSQL); load test before and after in `docs/test-report.md` | The advisory lock works within one PostgreSQL database. Not tested across several databases or replicas writing through different primaries. |
| Structured logs and redaction | Done | `tests/unit/test_redaction.py`, `tests/unit/test_audit_chain.py`, `tests/security/test_privacy_and_prompt_injection.py` (re-run in phase 2, all pass) | Log shipping, retention and access control for logs. |
| Non-root containers | Done (API, MCP); not done (web) | `docker inspect`: API and MCP run as uid 10001; web nginx master runs as uid 0 | Switch the web image to an unprivileged nginx image. |
| Read-only root filesystem | Done (API, MCP, web) | `docker inspect` ReadonlyRootfs=true; `read_only: true` and tmpfs in `docker-compose.yml` | None for this control. |
| Capabilities dropped, no-new-privileges, resource limits | Done (API, MCP); partial (web) | `cap_drop: [ALL]`, `mem_limit`, `cpus`, `pids_limit` in Compose; `docker inspect` shows CapDrop=[ALL] for API and MCP | Web keeps default capabilities. Tune limits from real traffic. |
| Health checks retained | Done | `docker compose ps` shows healthy for api, mcp, web, postgres after the hardening | None. |
| No secrets baked into images | Done | Dockerfiles copy source only; secrets come from environment variables | Verify with an image scanner (see scanner rows). |
| Python dependency audit (`pip-audit`) | Done | `docs/test-report.md`: 24 known vulnerabilities in 7 packages before; no known vulnerabilities after the upgrade | Re-run on every lock change. |
| Python lint (`ruff check`) | Done | `docs/test-report.md`: 2 findings before, 0 after | None. |
| Frontend production dependency audit (`npm audit --omit=dev`) | Done | 0 vulnerabilities before and after | Re-run on every lock change. |
| Container image scan (Trivy) | Not verifiable here | `trivy` is not installed | Install Trivy and scan the three images. |
| Container image scan (Docker Scout) | Not verifiable here | `docker scout` v1.18.3 is installed but requires a Docker Hub login; no scan was run | Log in and run `docker scout cves` on the three images. |
| Load test (fixed concurrency, p50, p95, error rate) | Done for one local host only | `scripts/load_test.py`; results in `docs/test-report.md` | Production-scale load, a separate load generator, and a real database size. |
| Key Vault for secrets | Done in Bicep (not deployed) | `deploy/azure/main.bicep`: Key Vault with RBAC, purge protection, secrets referenced by managed identity; `az bicep` not run | Deploy, then verify secret resolution from the Container Apps. Azure OpenAI key must be placed in the vault out of band. |
| Managed identity per Container App | Done in Bicep (not deployed) | `deploy/azure/main.bicep` (separate API and MCP identities) | Verify role assignments in a subscription. |
| PostgreSQL with pgvector allow-listed and TLS enforced | Done in Bicep (not deployed) | `azure.extensions = VECTOR`, `require_secure_transport` in `deploy/azure/main.bicep` | Run `CREATE EXTENSION vector` in the target database. |
| Bicep build | Done | `bicep build deploy/azure/main.bicep` exit 0, no diagnostics | `az bicep build` and `what-if` need the Azure CLI, which is not installed here. |
| CI workflow runs the same commands as the test report | Not verifiable here | `.github/workflows/ci.yml` parses as YAML; it has not been run | Run it on a hosted runner. Expect the ruff and audit steps to show the real results. |
| Penetration test | Not verifiable here | None | Independent penetration test. |
| Clinical safety and privacy review | Not verifiable here | None | Clinical safety, privacy and legal review before any real use. |
| Retention and deletion automation | Not verifiable here | None | Policy, implementation and tests. |
| Backup and restore of PostgreSQL | Not verifiable here | None | Backup policy and a tested restore. |
| Azure deployment | Not verifiable here | Not deployed; no Azure resources created | Real subscription, images in a registry, secrets in the vault, network design. |
