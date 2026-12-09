# Phase 14 — Enterprise AI Application & Workflow Integration

**Status:** Planned / implementation not yet accepted  
**Development branch:** `phase14-enterprise-workflows`  
**Immutable baseline:** `phase13-local-accepted` → `7e5563311969149f190e5f947efdac3970bd03c4`  
**Scope:** Local development, no public production deployment or paid-model dependency.

## Purpose

Create one cohesive, owner-isolated workflow capability on top of the existing Django REST, Keycloak, PostgreSQL/pgvector, LangGraph, Celery/Redis, React, and local Ollama architecture. Reuse the existing durable agents, tool registry, approval, monitoring, and retrieval services. No new always-running infrastructure by default.

## Single consolidated work package

1. Baseline audit and interface inventory. Verify current routes/models/permission boundaries and reuse candidates before writing code.
2. Workflow definition contract. Versioned JSON workflows with validated, bounded steps, stable identifiers, strict input/output schemas, a publish/draft lifecycle, and explicit capability allowlists. No arbitrary Python, shell, SQL, or user-defined URLs.
3. Secure orchestration. Execute approved step types through existing framework adapters; enforce owner/sub identity derived from validated JWT, document scope, quotas, deadlines, concurrency caps, cancellation, and safe retry/idempotency rules.
4. Durable execution. Persist run/step state, sanitized events, failure reasons, timestamps, input references, and output references. On restart, reconcile ambiguous in-flight executions without duplicating external side effects.
5. Human approval and error handling. Integrate existing authorization/approval handling; bind approval to exact action/args digest and authenticated owner, with expiry and replay rejection. Fail closed when authorization is uncertain.
6. Workflow API and UI. Add authenticated CRUD/versioning, validation, start/cancel/resume, run history, bounded event inspection, and clear failure/execution status. Keep existing chat, artifact, and evaluation UI intact.
7. Local workflow templates. Deliver at least: (a) owner-scoped knowledge retrieval → grounded response and (b) bounded retrieval → synthesis → evaluation/report. Only enable templates with supported local model/framework routes.
8. Observability/evaluation. Add sanitized run trace, per-step duration, provider calls, failures, safety flags, and baseline-vs-workflow evaluation using approved synthetic fixtures.
9. Comprehensive compatibility/security tests. Include owner isolation, JWT failures, malicious payloads, prompt-injection isolation, tool permissions, cross-owner approval, side-effect replay, cancellation races, worker crash/recovery, cache and quota interference, SSE parsing, migrations, browser tests, and all existing phase regression gates.
10. Documentation, restore rehearsal, immutable Git release checkpoint, and a single final operator acceptance report.

## Acceptance rules

- Run focused tests during implementation, but **only one consolidated final release gate** after all changes and review.
- No claimed test count or performance gains until measured. Keep repeatable timings and baseline evidence.
- Existing Phase 13 features and owner data remain intact; database schema migrations are forward-only and reviewed before execution. Never reset existing volumes.
- All local smoke runs are explicitly scoped to synthetic or safe test data. Automated CI must not invoke paid AI providers.
- Any external connector, web request, or mutation requires separately approved capability and tightly bounded configuration. No generic network-fetch or arbitrary code-execution workflow.
- Store secrets, private prompts, evaluation artifacts, model outputs, tokens, and backup archives outside Git; limit logs and redact sensitive values.
- Document unsupported routes, residual risks, and manual checks. Preserve `phase13-local-accepted`; create a Phase 14 tag only **after** passing the final gate and verifying the exact candidate commit plus protected backup.
- Phase 14 completion is local-development acceptance, **not** a production deployment certificate. Comprehensive infrastructure/security audit remains after Phase 16.

## Suggested single acceptance evidence

- Source SHA and clean working tree
- All relevant backend/frontend regression suites and successful production frontend build
- Synthetic multi-user owner isolation and forced-failure/recovery scenarios
- Authenticated UI workflow creation → execution → approval/cancel → run inspection, with actual local execution where supported
- Isolated DB restore verification plus two integrity-tested encrypted backup copies
- CI status verified for the candidate SHA
- Final report with limitations, evidence hashes, and verified local/remote release tag

## Dependency and risk notes

The existing durable agent and generation systems overlap with the proposed workflow executor. Prefer an adapter that composes current systems over a third parallel scheduler. Keep Langflow optional since startup/runtime overhead is significant on the resource-constrained laptop. Retain 8 GB laptop-compatible execution budgets. Revisit full cross-laptop restore and public-deployment security at their agreed later checkpoints.
