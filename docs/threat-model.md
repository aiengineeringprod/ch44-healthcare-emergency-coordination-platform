# Threat model (STRIDE)

Scope: the API, the MCP server, the UI and the PostgreSQL database in the Compose stack, plus the Azure Bicep target.
Data: synthetic only. The design still assumes that real health data could be introduced later, so the controls are
written to fail closed. Each row names the control and the test that exercises it.

| STRIDE | Threat | Control | Tests |
|---|---|---|---|
| Spoofing | Forged or replayed bearer token | JWT signature, audience, issuer and expiry checked; dev issuer refused in production; `validate_safety()` refuses weak production config | `unit/test_security_tokens.py`, `security/test_authz_and_tenancy.py::test_unauthenticated_and_malformed_tokens_get_401` |
| Spoofing | Approver impersonation or self-approval | Policy: approver role must match, requester cannot approve own action | `unit/test_policy.py`, `security/test_authz_and_tenancy.py::test_requester_cannot_self_approve` |
| Tampering | Changed action parameters after approval | Parameter hash binding; mismatch blocks execution | `security/test_authz_and_tenancy.py::test_binding_mismatch_blocks_execution` |
| Tampering | Edited or deleted audit rows | Hash chain per tenant; `chain_valid` in export and timeline | `integration/test_primary_workflow.py` (chain check), `unit`/`verify_chain` path |
| Tampering | Injected instructions in documents or notes | Untrusted delimiters, injection flags, no authority from retrieved text | `security/test_privacy_and_prompt_injection.py::test_prompt_injection_in_notes_creates_no_authority`, `integration/test_ingestion_and_knowledge.py::test_injected_document_is_flagged_and_cannot_authorise` |
| Repudiation | Denying an approval or execution | Audit events carry actor subject and role, decision, approval id, correlation id | `integration/test_primary_workflow.py`, `security/test_authz_and_tenancy.py::test_wrong_role_cannot_approve_and_denial_is_audited` |
| Information disclosure | Cross-tenant reads | Tenant filter in every repository query; cross-tenant returns 404 | `security/test_authz_and_tenancy.py::test_cross_tenant_access_is_404_not_403`, `test_tenant_b_board_excludes_tenant_a_beds` |
| Information disclosure | Encounter data without justification | Break-glass with reason (20+ chars), time limit (max 30 min), audit; view limited to five fields | `security/test_privacy_and_prompt_injection.py::test_encounter_view_requires_break_glass`, `test_break_glass_grants_minimum_necessary_view_only` |
| Information disclosure | Personal or health data in logs, audit or exports | Key-based and pattern-based redaction; MCP minimum-necessary projection | `unit/test_redaction.py`, `security/...::test_audit_export_redacts_sensitive_details`, `mcp_server/tests/test_guards.py` |
| Information disclosure | Stack traces or secrets in errors | Generic 500 problem body; readiness reveals no detail | `failure/test_failure_injection.py::test_unexpected_error_hides_internals`, `test_database_outage_is_reported_as_503` |
| Denial of service | Request floods on write paths | Per-subject fixed-window rate limit (429) on write endpoints | `security/test_rate_limit_and_errors.py::test_rate_limit_returns_429_problem` |
| Denial of service | Hung external calls | Per-node timeouts; per-action timeout; UNKNOWN_OUTCOME path | `integration/test_orchestrator_control.py::test_node_timeout_moves_run_to_timed_out_and_is_resumable`, `failure/...` |
| Elevation of privilege | Missing scope on a route | `require(scope)` on each route; scope table in `docs/api.md` | `contract/test_openapi_contract.py`, `security/...::test_missing_scope_is_403` |
| Elevation of privilege | Replayed approval token | Atomic single-use claim, then `APPROVAL_NOT_USABLE` | `security/...::test_token_is_single_use_and_bound_to_requester` |
| Elevation of privilege | Non-allowlisted tool | Registry lookup forbids unlisted tools | `unit/test_tools_and_embeddings.py::test_unlisted_tool_is_forbidden`, `mcp_server/tests/test_guards.py::test_unlisted_tool_is_refused` |
| Unsafe agency | LLM output authorises or executes | Agents only propose; execution needs human token and policy; LLM output is text only | `e2e/test_surge_scenarios.py`, `unit/test_agents.py::test_governance_flags_clinical_language_in_agent_text` |
| Unsafe agency | Clinical advice | Scope guard refuses diagnosis, triage, treatment, medication and dosing requests (API, ingestion search, MCP) | `unit/test_clinical_guard.py`, `eval/test_golden_evaluation.py::test_refusal_of_clinical_prompts_is_complete` |
| Unsafe agency | Duplicate external write after timeout | Idempotency key per action; reconcile before any retry; single write asserted | `failure/test_failure_injection.py::test_timeout_after_write_yields_unknown_outcome_then_reconciles_without_double_write` |

## Residual risks and gaps

- The demo issuer uses a shared HS256 secret for local use. Production needs an OIDC provider with JWKS validation
  (not implemented here).
- Rate limiting is in-process. Several replicas would need a shared store.
- The approval token is returned in the API response to the approver and is shown in the UI. Production should deliver it
  through a channel that is not browser-visible (for example a secure, time-boxed notification).
- Row-level security in PostgreSQL is not enabled. Tenant isolation is enforced in repositories and tested.
- Audit hash chain detects tampering but does not protect against a database administrator who rewrites the whole chain.
  External anchoring of the head hash is recommended.
- The MCP server is reachable on its port without a network-level control in the demo. Production should place it behind
  private networking and authenticate the calling client.
- No penetration test, no dependency-vulnerability scan has been run as part of this build.
