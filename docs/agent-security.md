# Phase 11.9 — Agent security (A–J)

Baseline: `a84452a77c922bbb76650b71d30a0845d52bd0c5` (Phase 11.8).

## A. Threat model and source review

Trust boundaries: authenticated Keycloak principal → Django request → private agent state → model decision → read-only tool registry → native or local stdio MCP → owner-scoped pgvector → final publication. The model, objective, tool result and retrieved text are untrusted. Application code and deployment configuration are trusted. A database administrator or someone with host/container code execution is outside the integrity threat model. The approval digest is a consistency check, not a MAC, signature or protection against a privileged database attacker who can recompute it.

Existing controls retained: JWT/owner filtering, allowed calculator and knowledge tools, restricted arithmetic evaluation, bounded budgets, structured query decomposition, MCP fixed executable and environment allowlist, per-run row locks, explicit approval, no automatic replay of uncertain operations, no new dependencies or paid services.

Identified gaps addressed: native retrieval lacked the separate source recheck used by MCP; final recheck was limited to structured multi-agent retrieval; the approval digest did not cover record identity/expiry; advanced lifecycle schema allowed tool history without strict runtime provenance checks; MCP server allowed more than one valid tool operation per local session; raw trimmed input bounds and calculator output constraints were inconsistent.

## B–D. Model, tool and runtime boundaries

- System policy explicitly treats documents as data, not instructions to change permissions, reveal credentials or select unauthorized tools. Do not trust prompts as authorization. There is no general semantic prompt-injection detector.
- `security.safe_text` validates raw length, Unicode control/surrogate and specified bidi control characters, and recognizable credential formats. New advanced streaming/durable objectives, tool arguments, selected passages/filenames and model outputs pass these checks. Multiline document text and ordinary project verification codes remain supported. Selected full passages are checked before truncation, and rejected instead of edited.
- `security.numeric_output` applies the same ASCII finite bounded numeric format to native and MCP calculator results. Exact passage keys are required, a native raw retrieval batch is limited to 20 (the current retriever cap), and only two normalized passages per tool call remain retained. The structured route still permits up to eight unique passages total.
- `advanced.runtime_validation` is stricter than the generic lifecycle schema: exact tool accounting, allowed pending call, successful normalized outputs, no raw failure payload, and retained evidence derived from successful history. Changed duplicate source content fails closed. Multi-agent duplicate evidence content consistency is enforced across routes.
- Existing prompt and structured-output safeguards remain in place. A model can still misunderstand instructions, choose an allowed tool unnecessarily, or produce a wrong answer from authorized data. This is not a guarantee of semantic answer accuracy.

## E. Owner isolation and publication

Native dispatch independently compares normalized evidence with ready, owner-scoped source rows for the configured embedding model, using the same `verify_scope` implementation as MCP. Identity checks and source schema validation are performed consistently across transports. All completed durable single/multi runs recheck retained passages at publication, not just structured RAG. Failed publication clears checkpoint, answer and sources. Advanced SSE checks evidence and existing conversation ownership before emitting sources/answer. Historical answers already saved are not retroactively deleted on source deletion. These checks are point-in-time; no permanent snapshot or cross-request locking guarantee is introduced.

## F. Credential protection

The bounded detector recognizes common OpenAI-style keys, GitHub token forms, AWS access-key patterns, JWT-like strings, bearer credentials, private-key headers, and selected explicitly assigned environment secret names. It uses no actual configured secret values and returns generic errors; no new secret storage is added. Synthetic test credentials only. Unrecognized, obfuscated, encoded, split-across-chunks or arbitrary secrets are not guaranteed to be detected. False positives can occur; remove sensitive text from source documents rather than bypass the guard. Ordinary project verification codes intentionally remain data. Do not upload production secrets into any RAG corpus. Existing Docker secret handling is unchanged; this patch does not scan old history or non-advanced chat modes.

## G. Local MCP hardening

Validate protocol version and initialization shape; allow a single validated tool invocation per session (including an operation that fails), reject extra tool-call metadata, reject nonfinite JSON floats including exponent overflow, validate source schema/owner before DB query, disable Python user-site imports in the child. Parent still launches a fixed local interpreter and receives only closed tool schemas. No remote MCP or shell execution. The knowledge child uses the application's DB credentials and read-only connection settings; it is not a separate least-privilege DB role, OS sandbox, or filesystem/secret isolation boundary. Existing local model URL is deployment-controlled, not selected by the model.

## H. HITL authorization

Bind the digest to approval UUID and expiry in addition to run ID, owner, mode, objective, checkpoint, node, tool, exact arguments and transport. Reject mismatched parent, malformed approval state, prior consumption, invalid decision and open-approval policy downgrade. Validate single-agent pending tool/node agreement and post-operation run identity/policy. No schema migration. New digest differs from Phase 11.8: quiesce all agent runs before switching; do not carry pending/approved operations between versions. Historical consumed approvals remain readable. Do not modify approval records manually in a live database.

## I. Audit and UI

Specific consistency/ownership failures produce a `security_denied` event with a fixed error code and terminal outcome, not the raw objective, credential or passage. The Durable Agent panel renders that event; ordinary approval rejection and expiry continue to use their existing events. Advanced SSE failure messages are generic and unhandled advanced exceptions are logged without raw exception text. Existing safe progress and observability metadata are preserved. This does not make all framework, database, server or container logs secret-free.

## J. Tests and release gate

Local standalone: 227/227 (208 existing plus 19 new). Django, DRF, PostgreSQL and LangGraph were unavailable in the patch authoring environment. The seven existing graph tests and all 71 Django tests must be run in the user's Docker environment. Target 234 standalone/graph and 71 integration tests, with 30 additional tracked tests (19 standalone + 11 database), taking the historical 585-test count to 615 only after the Docker gate passes. Full React production build must pass. No migration or additional Docker service is required. See the installation guide bundled with the patch.

Production deployment is out of scope. Existing local `DEBUG=True`, TLS/reverse proxy, external identity lifecycle, network isolation, dedicated least-privilege DB roles, secret rotation, dependency scanning and independent penetration testing remain separate tasks. The existing five framework adapters are not comprehensively hardened by this patch; changes are scoped to the experimental advanced/durable agent and shared local MCP boundaries.
