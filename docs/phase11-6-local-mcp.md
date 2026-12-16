# Phase 11.6 — local MCP tool transport

Baseline: `phase11-agentic-ai`, `f47dfb9` (Phase 11.5F).

## Scope and architecture

The existing Advanced Agent and durable single/multi-agent controllers call the same closed registry. `RAG_AGENT_TOOL_TRANSPORT=native` (the default) keeps the original in-process behavior. `RAG_AGENT_TOOL_TRANSPORT=mcp` uses the local MCP client, which starts a short-lived trusted Python stdio server for each tool call. No new Docker service, TCP port, paid API, dependency, or database migration is required. Existing standard RAG and other framework routes are not converted to MCP.

The bounded implementation speaks the **legacy MCP 2025-11-25 JSON-RPC 2.0 stdio protocol**, not the full 2026-07-28 specification. It implements `initialize`, `notifications/initialized`, `ping`, `tools/list`, and `tools/call`. The client checks the fixed server identity, negotiated version, exact tool names, schemas and annotations before each call. A successful result includes both serialized text content and `structuredContent` with a `result` property. The client rejects malformed, inconsistent, oversized or miscorrelated messages. Only the application's trusted server executable is supported; arbitrary external MCP servers, network transports, OAuth, resources, prompts, sampling, write tools, and SDK interoperability are outside the implementation. The official MCP SDK is not a runtime dependency. Reference: https://modelcontextprotocol.io/specification/2025-11-25/basic/transports and https://modelcontextprotocol.io/specification/2025-11-25/server/tools.

### Files

- `advanced/registry.py`: selects the trusted transport and preserves the native dispatch and argument contract.
- `mcp_local/protocol.py`: protocol version, tool schemas, framing, structured result validation and safe error codes.
- `mcp_local/client.py`: subprocess lifecycle, discovery, calls, cancellation, deadline and returned evidence scope verification.
- `mcp_local/server.py`: initialized stdio session and read-only dispatch; server-bound identity; parent-death signal.
- `mcp_local/django_settings.py`: minimal Django configuration for knowledge retrieval in the child, including PostgreSQL read-only connection settings.
- `mcp_local/diagnostics.py`: discovery and calculator smoke check, without exposing owner data or secrets.
- `mcp_local/protocol_test.py` and `integration_test.py`: protocol, process, controller, owner, database and durable/API integration coverage.
- Controllers, stream adapter and durable drivers: preserve state/limits and record sanitized MCP tool transport/error metadata; UI shows the actual transport.

## Security and operational boundaries

- Only `calculator(expression)` and `knowledge_search(question)` are exposed. Unknown tools and extra arguments, including owner IDs, fail closed.
- The authenticated owner is resolved by the existing server-side authorization flow; the subprocess receives that identity in a private environment, not tool arguments or model context. The server uses the existing owner-filtered retrieval and local embedding check. The parent rechecks returned document/chunk identities, filenames, page numbers and bounded text against its authorized ready-document collection.
- Calculator sessions do not receive database credentials. Knowledge sessions inherit only the active database connection fields and selected retrieval settings. Django authentication signing keys and paid API environment keys are not forwarded. The child is trusted code in the same OS/container security boundary, not a sandbox; its database credential is the existing application credential, and read-only connection settings are defense in depth, not a separate least-privilege role. Mounted secrets may still be accessible to the trusted process.
- The child uses the active Django database name, including the isolated test database, rather than blindly inheriting the production database name. The read-only PostgreSQL connection uses 5 s connect and 30 s statement timeouts. Parent-side database scope revalidation uses the existing Django connection and is not forcibly interrupted by the subprocess deadline.
- Each local stdio session is bounded to 64 KiB per JSON frame, 10 s for discovery/calculation or 120 s for knowledge calls. Durable cancellation polls the existing cancellation flag; timeout or cancellation closes/kills and reaps the subprocess. A Linux parent-death signal also handles ordinary worker process death. This does not guarantee that a disconnected Ollama HTTP request immediately stops computation. Browser abort remains subject to the existing non-durable chat cancellation semantics.
- No silent fallback, automatic retry, or budget refund. Native rollback must be explicitly selected by the operator. Existing uncertain-checkpoint recovery remains unchanged.
- Only fixed MCP status/error codes are added to execution history and graph progress. Do not log raw tool inputs/outputs, exception strings, credentials or owner identity. Source evidence is still untrusted data, and the existing general model verification limitations remain.

## Deployment and rollback

Run commands in the repository root in Windows PowerShell. Confirm no queued or running durable jobs before stopping or recreating the agent worker. Apply and test on the Phase 11.5 checkpoint. Leave the environment on native during initial regression checks. After they pass, edit the existing local `.env` (do not commit it) to add/update `RAG_AGENT_TOOL_TRANSPORT=mcp` exactly once. Recreate only backend and agent-worker using `docker compose up -d --no-deps --force-recreate backend agent-worker`; restarting is insufficient for an env-file change. No image rebuild is needed. If rollback is needed, set the same variable to `native` and recreate the same services after active runs settle.

## Diagnostics and acceptance

```
docker compose exec -T backend python -m ai_frameworks.langgraph_agent.mcp_local.diagnostics
docker compose exec -T agent-worker python -m ai_frameworks.langgraph_agent.mcp_local.diagnostics
```

Expected in MCP mode: `status=ok`, `configured_transport=mcp`, `configured_dispatch=mcp`, protocol `2025-11-25`, tools `calculator` and `knowledge_search`, calculator result `3000`.

New tests: 27 pure Python protocol/controller tests; 8 Django TransactionTestCase tests using a synthetic loopback embedding service (no actual model required); 3 TypeScript stream parser tests. Run existing Advanced and Multi-Agent tests as well. Run the Django tests only through the Django test runner with an isolated test database; do not execute them against application data. The Docker environment is needed for Django/pgvector/LangGraph and the full React build.

Live checks: multi-agent calculator `Calculate 25 * 12 and explain the result.` (300; MCP marker); Project Atlas grounded calculation from Phase 11.5 (SGD 3,000 and valid citation, both MCP tool markers); Advanced Chat and Durable Single calculator calls (MCP marker); multi-agent `Calculate 10 / 0.` (controlled tool failure, MCP error code). Validate separate-owner retrieval using the automated database tests. Do not mark Phase 11.6 complete until Docker tests and live checks pass.
