# Phase 11.7 — Durable human approval

Baseline: 9ec0e1bcf75761d6031f7a12c9e43858f57d5eb8. Applies to durable Single Agent and Multi-Agent runs. Ordinary streaming Advanced Agent remains unchanged. No new tools, services, paid APIs, or packages. Requires chat migration 0008_agent_approval before starting the new worker or API. Do not change tool transport during a pending approval.

## Policy and lifecycle

Automatic is the backward-compatible default; manual requests require the authenticated owner to approve each existing read-only calculator or knowledge_search invocation. The local model may plan before approval. This is user-selected HITL for existing safe tools, not a system-wide authorization rule for future write tools. No model-generated approval decisions. Rejection stops the run (failed/approval_rejected); expiration stops the run (failed/approval_expired); cancellation remains cancelled. Pending and approved-but-unconsumed approvals expire 15 minutes after creation; expiry is enforced at decision and consumption and swept while the worker polls. A busy/stopped worker may delay the visible status update, but an expired approval cannot be consumed.

Single-agent planning already prepares pending_tool_call in its checkpoint; its tool budget is reserved at planning (not evidence that a tool executed). The multi-agent driver now separates preparation from dispatch, storing the exact validated arguments and settled model counters before pausing. It does not repeat the model preparation after approval. The approval record binds run ID, owner, objective, mode, node, checkpoint, tool, canonical arguments and host transport using SHA-256. This detects state drift; it is not a MAC or protection against a privileged database administrator. The approved operation and in-flight flag are committed atomically before invocation. A crash after consumption is treated as uncertain execution, never automatically replayed. A crash before claiming/consuming the approval can recover a settled approved checkpoint. No database transaction spans a model or tool call. Previous evidence is revalidated against currently authorized database rows at resumption (not a permanent guarantee against concurrent changes after that check).

Paused runs count towards the existing per-owner and global active-run limits but do not occupy the worker or hold an MCP subprocess open. A later queued run can execute while one awaits approval. Every mutation locks the AgentRun row first; the conditional unique constraint permits only one pending or approved request per run. Approval actions are bound to run and approval IDs; duplicate/stale requests return conflict instead of executing twice. Only the run owner can inspect arguments or decide. Approval records and private checkpoints remain in PostgreSQL; event payloads contain status, approval ID and tool name, not tool arguments or evidence. Terminal runs clear checkpoints; approval arguments remain in the private audit record until the owner deletes the finished run (cascade). No approval data is added to public observability metadata.

## API

POST /api/chat/agent-runs/ accepts optional approval_policy: automatic | manual (default automatic). Policy is part of idempotency identity. GET run detail exposes the open approval to the authenticated owner only. POST /api/chat/agent-runs/{run_id}/approvals/{approval_id}/ accepts exactly {"decision":"approve"} or {"decision":"reject"}. HTTP 404 for other owners/nonexistent records, 409 for stale/duplicate/expired/drifted operations. Existing cancel API cancels pending/queued approvals. DELETE rejects active runs including awaiting_approval.

## Validation commands (from repository root, Windows PowerShell)

Stop agent-worker when there are zero queued/running/awaiting_approval runs. Back up the production database first, apply the patch, migrate, and do not submit chat/agent requests during maintenance. Run the database preflight (test database must be absent), then:

```powershell
docker compose exec -T backend python -m unittest chat.approval_policy_test ai_frameworks.langgraph_agent.mcp_local.protocol_test ai_frameworks.langgraph_agent.multi.engine_test ai_frameworks.langgraph_agent.multi.graph_test -v
docker compose exec -T backend python manage.py test chat.approval_test chat.multi_test chat.durable_test ai_frameworks.langgraph_agent.mcp_local.integration_test ai_frameworks.langgraph_agent.advanced.api_integration_test --verbosity 2
docker compose exec -T backend python manage.py check
docker compose exec -T backend python manage.py makemigrations --check --dry-run
docker compose exec -T frontend npm run build
```

Expected 92 standalone tests (88 previous + 4 new) and 55 Django tests (35 previous + 20 new). Local review executed 88 standalone tests without the four graph tests (LangGraph unavailable); Django/pgvector, full frontend build and live acceptance remain pending. Test fixtures for MCP knowledge use a local fake embedding service and the isolated test database, not the production KB. The TSX was syntax-transpiled, not fully type-checked locally.

## Live acceptance

Select Durable Agent / Multi-Agent / Human approval before each tool. Queue `Calculate 25 * 12.`: pending calculator with exact expression, no actual tool execution yet. Approve: result 300. Queue `Calculate 15 * 4 first, then subtract 10 from the result.`: approve first expression and then `(60) - 10`; result 50. Queue another and reject, or cancel: no protected tool executes. Queue a pending run and restart the agent-worker; pending approval must remain, then approve. While one awaits approval, queue an automatic run (respect two active runs per owner), confirm it finishes. Check automatic mode and durable Single Agent manual mode. Use the existing Atlas objective to verify knowledge and calculator approvals and cited total. Keep MCP configured in both services; execution events should carry tool_transport=mcp. Expiration and unauthorized/duplicate decisions are covered by integration tests; expiration may also be tested by leaving a request pending for 15 minutes.

Do not commit until Docker regression tests, migration check and browser acceptance have passed. Review staged changes and exclude credentials and generated artifacts. Avoid destructive rollback of migration 0008 if approval records must be retained; backup first and review recovery separately.
