# Phase 11.12 — System integration

Baseline: f4c4d0b. Preserve the five framework routes, local Ollama, optional OpenAI, Keycloak, PostgreSQL/pgvector, durable workers, MCP one-operation lifecycle, HITL, evidence validation and bounded embedding caching. No new dependencies, services, migrations or cloud requests.

## Integration changes

- Failed DRF SSE requests use JSON rendering; successful streams retain SSE framing. Non-object requests are rejected before field access. Agent UI errors are status-based and do not echo arbitrary response bodies.
- The workspace API reference is memoized. Frontend execution selection validates incompatible provider/engine/mode and attachment combinations before dispatch; backend validation remains authoritative. Durable polling uses a revision guard to discard older responses after mutations and selection changes.
- Authenticated GET `/api/diagnostics/system-readiness/` is manual, local-only and no-store. It has no page in the web app; the operational smoke check uses it. It checks SQL and a synthetic pgvector operation, fixed local HTTP endpoints and configuration. No user documents, inference, credentials or arbitrary URLs. Endpoint success means connectivity, not model/workflow readiness. Configuration is not execution proof. Separate workers and MCP execution are explicitly not checked in the browser snapshot.
- Administrator CLI `python manage.py system_integration_check` checks local infrastructure; `--worker agent_worker` or `--worker generation_worker` observes only the PID 1 command in its own container. Use actual job acceptance and MCP diagnostics for functional checks. Local probes reject external or unexpected URLs and redirects. Network timeouts are per request, not a global execution deadline.
- Existing observability duration summary includes only finite measured values and displays its denominator. Agent fixture scoring is unchanged; instructions clarify the exact required decisions.

## Exact live fixture objectives

Use Durable Multi-Agent, Ollama, existing synthetic Atlas documents. Keep objective punctuation exactly as shown.

| Objective | Policy | Action / expected |
|---|---|---|
| Calculate 25 * 12. | automatic | 300 |
| Calculate 45 * 12. | manual | Approve; 540 |
| Calculate 55 * 12. | manual | Reject before dispatch |
| Search my knowledge base for Project Atlas's database, authentication service and equipment unit price. | automatic | PostgreSQL, Keycloak, SGD 120; 3/3 |
| Search my knowledge base for Project Atlas's database, authentication service and equipment unit price. | manual | Approve every requested search; same facts |
| Search my knowledge base for Project Unknown987's database. | automatic | Abstain after two bounded searches |
| Search my knowledge base for Project Unknown987's database. | manual | Approve FIRST search, reject SECOND search |

Latest exact objective/policy matches within the last 50 saved runs determine fixture scores. Do not delete failures or alter scoring to force a pass. Existing Atlas and Unknown987 synthetic corpus assumptions must hold. Refresh fixture evaluation; target 7/7. Run remaining cases first and repeat older passing cases only if they age out.

## Lifecycle and acceptance

With no other active execution, submit `Calculate 63 * 12.` with manual policy. Wait until awaiting approval; refresh browser and select the same run. Restart agent-worker only while it is waiting (no running/queued jobs), then approve the original pending operation; expect 756 and one consumed approval. Separately submit `Calculate 64 * 12.` manually, wait for approval, request cancellation; expect cancelled and no tool dispatch. Do not intentionally interrupt in-flight real operations; automated recovery tests exercise uncertain execution. Verify five standard RAG routes using synthetic Atlas, existing local models and configured Langflow RAG. Do not call optional paid providers. Verify diagnostics, historical evaluation, cache telemetry and safe 400 errors with synthetic credential-like strings only.

## Regression and limits

New tests cover pure probe and worker-command validation, authenticated readiness/JSON errors, seven fixture cases through the real durable MCP driver with synthetic embeddings, five RAG routes with controlled generation/provider stubs, manual cancellation/replay, and frontend polling/selection/error handling. Real service connectivity, full Django/PostgreSQL/graph tests, React production build and browser checks must be verified in the target Docker environment. No production security certification; local readiness is a point-in-time snapshot. No new persistent MCP process or resource tuning.
