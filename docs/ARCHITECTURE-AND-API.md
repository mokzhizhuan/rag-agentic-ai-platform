# Architecture and API — Part 2 release candidate

Source reviewed from `53927daf0d6f2a04326a1c9aa258f00fbc078136`. This is a developer guide, not a complete OpenAPI specification. Use the actual views and tests for exact validation, payloads and response details.

## System boundaries

| Layer | Source | Responsibility |
|---|---|---|
| React | `frontend/src/App.tsx`, `hooks/`, `features/`, `services/api.ts` | Keycloak login, workspace UI, request and SSE handling, per-tab notifications. |
| Auth | `frontend/src/main.tsx`, `keycloak/rag-app-realm.json`, `backend/core/authentication.py` | Public PKCE client, backend RS256 JWKS/issuer/audience/expiry/identity checks. Do not trust client-supplied owner IDs. |
| REST | `backend/config/urls.py`, app views | Authenticated ownership checks, validation, JSON responses or SSE. |
| Retrieval | `backend/knowledge/{views,models,embeddings,retrieval}.py`, `ai_frameworks/langchain_rag.py`, `llamaindex_rag.py` | Owner/status/provider/model/document scope, chunk and cosine-distance filtering. |
| Chat | `backend/chat/views.py`, `providers.py`, `ai_frameworks/engine.py` | Conversation history, routing, stream generation, citations, attachments and memory where supported. |
| LangGraph legacy | `ai_frameworks/langgraph_agent/{graph,runner,nodes}.py`, `persistence/` | Existing read-only graph and PostgreSQL checkpointer with scoped conversation/thread identity. |
| Advanced streaming | `ai_frameworks/langgraph_agent/advanced/` | Request-local controller/graph, validated state, budgets, tool registry, cancellation and final answer. Not a durable job. |
| Durable execution | `backend/chat/{durable_models,durable_views,durable_execution,multi_execution,approvals}.py`, `chat/management/commands/agent_worker.py` | Independent persisted runs, events, approval records, explicit node driver and recovery. |
| Multi-agent | `ai_frameworks/langgraph_agent/multi/{engine,retrieval}.py` | Sequential supervisor and knowledge/calculation/general specialists, bounded synthesis and verification; deterministic structured fact path. |
| MCP | `ai_frameworks/langgraph_agent/mcp_local/{protocol,client,server,django_settings}.py` | Local one-operation stdio JSON-RPC, controlled tool discovery and dispatch, owner outside tool args, read-only DB configuration and independent parent verification. |
| Performance | `ai_frameworks/langgraph_agent/performance.py` | Temporary per-parent query-vector cache and allowlisted timings; fresh SQL authorization on every call. |
| Artifacts | `backend/artifacts/`, `management/commands/generation_worker.py` inside that app | Private media, generated artifacts, validated uploads, character anchors, job queue and cancellation. |
| Benchmarks and evaluation | `ai_frameworks/{benchmarks,evaluation}/` | Five-engine benchmarking, versioned historical integrated/native evaluation, scoped imported metrics and application quality. |
| Observability | `ai_frameworks/observability/`, `frontend/src/features/observability/` | Local safe metadata, optional sanitized cloud export, recent durable run metrics and deterministic fixtures. |
| Operations | `backend/core/{integration,integration_views}.py`, `scripts/release/` | Readiness, selected regression evidence, private backup and isolated logical restore gate. |

## Execution modes

| Mode | Route and semantics |
|---|---|
| Standard RAG | Custom Python, LangChain, LangGraph, LlamaIndex through chat; Langflow through protected separate RAG endpoint. Owner-scoped evidence; no web browsing. |
| Auto and read-only Agentic | Supported chat engines route to knowledge, calculator or general generation; this is not autonomous external action. |
| Advanced Agent | LangGraph + Ollama only, no attachments or conversation memory; request-local streaming. Max 5 iterations, 5 tool calls, 6 model calls. |
| Durable single | Independent PostgreSQL run, bounded controller, queued worker, persisted checkpoints. |
| Durable multi | Sequential supervisor, up to 4 tasks, 5 tool calls, 10 model calls; deterministic structured project facts support up to 3 fields and 2 retrieval rounds. |
| Langflow | Ollama RAG, configured controlled workflow, indexed authorized evidence; no chat-history persistence or direct attachment processing. |

The tool registry exposes only calculator and knowledge search. Native/MCP transport is configured by the operator, not chosen by the model. MCP is not an arbitrary remote server or an OS sandbox; no automatic fallback. Structured retrieval still embeds queries even when there are zero chat-model calls. All tools are read-only, but manual mode pauses before each exact operation.

### Durable lifecycle

`queued → running → awaiting_approval → queued → running → completed/failed/cancelled`

- Server derives owner from validated JWT; UUID4 `request_id` idempotency is unique per owner. Global queue limit 10 active runs, 2 per owner; worker/admission locks coordinate execution.
- Manual approval binds one exact tool, arguments, transport, run, checkpoint, identity and expiry (15 minutes). Approve queues continuation; reject stops with `approval_rejected`. Consumption is atomic with the in-flight marker. No automatic replay of uncertain in-flight tool work.
- Cancellation before dispatch closes open approval; running cancellation is cooperative/best effort. Terminal run deletion is explicit and owner-scoped. Refreshing the browser is not a new job. Historical event payloads can omit counters; display only recorded values.
- Restarting while awaiting approval preserves that approval boundary; this does not promise arbitrary in-flight recovery. The model/retrieval may still return wrong or incomplete content; publication checks do not prove semantic entailment.

## REST surface

All paths below use `http://localhost:8200` in this local setup. Except `/api/health/`, send `Authorization: Bearer <access token>`; do not paste real tokens into logs. `401` indicates authentication failure, `403` access denial, `404` unavailable/other-owner resource, `409` state or idempotency conflict, `429` queue/admission limit where applicable. Other validation and provider statuses are defined by each view.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health/` | Public API health. |
| GET | `/api/auth/me/`, `/api/ai/provider/` | Identity and provider configuration. |
| GET | `/api/diagnostics/system-readiness/` | Authenticated local, no-store snapshot; no inference. |
| GET, POST | `/api/knowledge/documents/` | List/upload own documents. |
| GET, DELETE | `/api/knowledge/documents/<pk>/` | Owned document detail/delete. |
| POST | `/api/knowledge/search/` | Semantic search. |
| GET | `/api/chat/conversations/` | List owner conversations. |
| GET, DELETE | `/api/chat/conversations/<pk>/` | Conversation detail/delete. |
| GET, DELETE | `/api/chat/conversations/<pk>/checkpoints/` | Legacy scoped graph checkpoint inspection/deletion. |
| POST | `/api/chat/ask/`, `/api/chat/ask-stream/` | Chat JSON/streaming; latter supports engine/mode/provider and applicable multipart attachments. |
| GET, POST | `/api/chat/memories/` | Owner memory preferences/items. |
| DELETE | `/api/chat/memories/<pk>/` | Delete own memory item. |
| GET, POST | `/api/chat/agent-runs/` | List/create durable runs. POST requires `objective`, UUID4 `request_id`; optional `mode`, `approval_policy`. |
| GET, DELETE | `/api/chat/agent-runs/<uuid>/` | Detail/events/approval, delete only terminal runs. |
| POST | `/api/chat/agent-runs/<uuid>/cancel/` | Request server-side cancellation. |
| POST | `/api/chat/agent-runs/<uuid>/approvals/<uuid>/` | `{"decision":"approve"}` or `{"decision":"reject"}`. |
| GET, POST | `/api/artifacts/`, `/api/artifacts/jobs/`, `/api/artifacts/characters/` | Owned artifacts, queued generation and character profiles. |
| GET, DELETE | `/api/artifacts/<pk>/`, `/api/artifacts/jobs/<pk>/` | Artifact detail/delete and job detail/cancellation. |
| GET | `/api/artifacts/<pk>/download/`, `/api/artifacts/<pk>/preview/` | Authorized private file access. |
| GET, POST | `/api/artifacts/<pk>/validate-project/` | ZIP project validation/report. |
| DELETE | `/api/artifacts/characters/<pk>/`, `/api/artifacts/jobs/<pk>/remove-failed/`, `/api/artifacts/jobs/failed/` | Remove owned character or failed job(s). |
| POST | `/api/benchmarks/compare/` | Selected frameworks; Ollama only. |
| POST | `/api/langflow/run/`, `/api/langflow/rag/` | Configured workflow execution; RAG accepts question only, requires feature flag. |
| GET | `/api/evaluation/`, `/api/evaluation/<pk>/` | Read-only owner-scoped imported experiment results. |
| GET | `/api/observability/`, `/api/observability/agents/`, `/api/observability/agent-evaluation/` | Execution metadata, recent durable metrics and fixture scoring. |
| POST | `/api/observability/<pk>/export/`, `/api/observability/<pk>/export/<provider>/` | Explicit optional sanitized trace export; not durable agent private content. |

Successful chat streams use server-sent events; HTTP validation errors render JSON, not SSE or an empty object. The browser stopping a stream is not proof of server cancellation. For durable execution, use the dedicated cancellation endpoint and inspect the saved status.

## Storage, trust and release constraints

- `ragdb`: knowledge, vector chunks, conversation/messages/memory, private-file metadata, artifact jobs, evaluation/observability, durable runs/approvals/events and legacy graph checkpoints. `keycloak`: user/realm/client identities. Keycloak subject IDs must match restored application owner IDs. Langflow named volume holds its SQLite/config/workflows. Private Django media and configuration/secret files are outside Git.
- `RAG_AGENT_EMBED_CACHE`: worker default enabled, other routes default disabled; optional shared `.env` setting overrides both. 64 entries, 120-second TTL, bounded vectors, per-parent tmpfs. A cache hit does not cache passages or bypass current ownership rechecks. No Redis; no guarantee of secure erase. Restart worker/change epoch after replacing model tag content.
- Readiness endpoint never accepts arbitrary URLs or credentials. Local HTTP reachability is not workflow/model success. Optional providers/traces are separate; use synthetic fixtures and local provider for testing.
- `DEBUG=True`, HTTP, Keycloak development mode, same local database role and loosely pinned dependencies are known deployment limitations. Current tree heuristic scans do not certify secret absence or history cleanliness. Historical tracked copies remain for explicit later review; never distribute private data or old images. No production claims, no cloud deployment, no full penetration test.
