# Phase 11.8 — structured agentic retrieval (experimental)

Baseline: `ac1eb83f56fc54658871388467340c79f3ad67c4` (Phase 11.7).

## Use

Select Durable Agent → Multi-Agent, then enter an explicit structured objective:

```
Search my knowledge base for Project Atlas's database, authentication service and equipment unit price.
```

The narrow grammar is `Search my knowledge base for Project <name>'s <fields>.`
Project names are a single alphanumeric, hyphen or underscore token (1–60 chars).
Request one to three distinct fields: database, database technology, authentication
service, authentication, equipment unit price, equipment cost per unit, verification
code. Unsupported grammar, mixed calculation objectives, ordinary chat and the
other four framework paths retain existing behavior.

This is a deterministic structured retrieval route, not a general LLM query
planner or universal semantic entailment verifier. It supports explicit positive
fact statements, such as `Project Atlas uses PostgreSQL as its database.`,
`Project Atlas uses Keycloak for authentication.`, and, in a recognized project
scope, `Each equipment unit costs 120 SGD.`. Unrecognized formulations abstain
rather than invent facts. A recognized standalone project header or explicit
positive project fact establishes scope for consecutive bare facts. An unrelated
clause clears scope. Mixed-project passages are not used for fact extraction.
Conflicting supported positive values are reported, not resolved arbitrarily.
This cannot detect every contradiction, negation, misleading document or indirect
prompt injection; it does not establish factual truth or exhaustive KB coverage.

## Execution

1. Parse and decompose the explicit objective; normalize aliases.
2. Search once using the project and all requested fields.
3. Assess accumulated evidence using supported sentence forms. If a field has no
   recognized value, issue one targeted rewrite for that field, unless already
   attempted. Reevaluate after each retrieval so newly covered fields are skipped.
4. Stop after coverage or after exhausting the bounded query list. Synthesize
   deterministic cited facts, explicit conflicts, and explicit unavailable fields.
5. Independently recompute the expected answer at the verification node; reject
   mismatched drafts. Before publishing a durable result, revalidate retained
   evidence against the authenticated owner's current ready chunks and embedding
   configuration. This is a point-in-time check, not a permanent source guarantee.

The first search is round 1; the focused searches form round 2. There are at most
four searches and eight distinct passages (two per search). Eight is specific to
this route so later contradictions are not silently discarded. Other multi-agent
routes retain their existing four-passage cap. The global task/tool/model limits
are unchanged. There are zero chat-generation model calls for this route, but
embedding inference and database work still occur on each search. No new cache.

Passages are deduplicated by document ID and chunk index, preserving initial
citation indices; changed text/page/filename under the same identity aborts.
Sources can include uncited retrieved candidates; citation numbers refer to their
stable positions, not to relevance ranks. Private checkpoint evidence is cleared
on terminal completion as before. The public execution history adds only bounded
round and coverage/conflict counts, not query strings or passage text.

## HITL and security

The existing Phase 11.7 manual policy pauses before every search, including each
refinement, with exact validated arguments. Resume uses the same prepared query;
no model-generated owner IDs, tool names, or transport choices are introduced.
Native and MCP searches use the same owner-scoped registry. Existing approval
digest, expiry, cancellation, recovery and evidence revalidation remain in force.
No migration, new dependency, service, paid API, or vector database is required.
Drain active runs before installing: active checkpoints are not migrated to the
new routing rules. The patch changes only the durable Multi-Agent structured route
and its nonpersistent LangGraph adapter, not ordinary streaming Advanced Agent.

## Verification

Standalone + graph (Docker):

```
python -m unittest ai_frameworks.langgraph_agent.multi.retrieval_test ai_frameworks.langgraph_agent.multi.engine_test ai_frameworks.langgraph_agent.multi.graph_test chat.approval_policy_test ai_frameworks.langgraph_agent.mcp_local.protocol_test -v
```

Expected 107 tests (102 standalone, 5 graph). Local environment lacks LangGraph,
Django and PostgreSQL; graph and DB integration tests require Docker.

Database integration (isolated test_ragdb only):

```
python manage.py test chat.approval_test chat.multi_test chat.durable_test ai_frameworks.langgraph_agent.mcp_local.integration_test ai_frameworks.langgraph_agent.advanced.api_integration_test --verbosity 2
```

Expected 60 tests. New integration tests use real pgvector and MCP subprocesses,
synthetic query-dependent embeddings, manual approvals, rejection, native dispatch,
foreign owner records and deletion immediately before final publication. No paid
API or real Ollama generation is required. Verify the DB preflight before running.
Build frontend using `npm run build` in its container. For live acceptance, use
existing Atlas knowledge, confirm citation coverage, then test a missing field,
manual approval/rejection, and old deterministic arithmetic. Do not commit until
Docker tests and browser acceptance pass.
