# Phase 14.1–14.8 — consolidated candidate

Base archive commit: `9c38edc97008341bb544c0ba7c026f91f62bfe49`. This is a local-development implementation candidate, not an accepted release.

## Scope

The Workflow Studio exposes four closed, sequential templates using custom Python retrieval, existing Phase 12 extractive compression/grounding and local Ollama. Create an immutable draft version, publish it, then start a run with an optional explicit document scope. Versions are never edited in place. PostgreSQL is authoritative for the run, evidence references, approval and bounded event history. A disposable Celery tick uses the existing worker and shares the advanced-agent session admission lock. Queue admission combines workflow and durable-agent counts under the existing transaction advisory lock. No additional service, model, dependency, external connector or paid API is required. Cancel and approval routes remain available at quota boundaries. A worker interruption during a step fails closed; only settled steps proceed. There is no automatic replay of an uncertain inference call.

Evidence references contain a document/chunk identity and a digest of filename, page and text. The original text is retrieved again through owner/document/model constraints before generation, approval and publication. The completed answer is withheld if evidence is no longer valid. Recognizable credential strings are rejected; arbitrary secrets and semantic prompt injection cannot be universally detected. The evaluation reports literal citation support, not correctness or relevance. Model generation count excludes embeddings and is not a token/cost measure. No raw retrieved chunks are stored in workflow state, but private question and answer text are retained in the database. Do not export those values to public logs or Git.

The approval step authorizes only local synthesis over the saved evidence references and question, never an external action. Cancellation is cooperative at step boundaries; already-running network calls may continue until their existing timeout. The expiry/deadline controls are enforced at admission/step boundaries and do not preempt arbitrary slow provider calls.

## Local installation

Before applying the patch, verify a clean branch and exact baseline; preserve the accepted Phase 13 protected backups. Close the browser UI and ensure no active jobs, approvals, ingestion or agent runs. Stop only backend, frontend and celery-worker before changing source (not PostgreSQL or its volumes). Review `git diff`, then run `docker compose run --rm --no-deps backend python manage.py migrate --plan`. Only after reviewing the additive workflow migration, restart the backend, which migrates automatically. Restart the existing worker and frontend after backend is healthy. No Docker build is necessary for the bind-mounted source if the accepted images and dependencies are present.

## Focused checks

Run with the existing database service healthy and no active jobs. Verify the test database is absent using the established release preflight before running tests; never pass `--keepdb` or `--noinput` to a test invocation against an unknown existing test database. The tests below use a disposable PostgreSQL test database and mocked model calls.

```
docker compose exec -T backend python manage.py check
docker compose exec -T backend python manage.py makemigrations --check --dry-run
docker compose exec -T -e RAG_DB_POOL=0 -e RAG_PHASE13_QUOTAS=0 -e RAG_AI_RESOURCES=0 -e EMBEDDING_PROVIDER=ollama -e AI_PROVIDER=ollama -e RAG_LANGSMITH_ENABLED=false -e RAG_LANGFUSE_ENABLED=false backend python manage.py test enterprise_workflows.validation_test enterprise_workflows.integration_test --verbosity 2
docker compose exec -T frontend npm run build
```

Browser acceptance: create and publish a workflow, run it against a synthetic owned document, check citations, then exercise approve/reject, cancel, idempotency and cross-owner access. Test unavailable evidence, worker interruption and the existing chat/agent/artifact routes. Hosted CI has an added explicit workflow test suite and triggers on the Phase 14 branch; the original Phase 13 regression inventory is preserved. Final gate and backup/restore adaptations for the new tables are Phase 14.9 work, not included here. The existing Phase 13 final gate must not be used to certify Phase 14.

## Deliberate limitations

This candidate is template-based rather than an arbitrary workflow graph builder. It does not yet add direct LangGraph/LangChain/LlamaIndex/Langflow workflow step adapters, autonomous multi-agent planning, general-purpose reusable approvals for external actions, custom step arguments, arbitrary DAGs, workflow deletion/renaming, artifact generation, baseline-vs-workflow semantic evaluation, or full provider-call accounting. Existing framework routes remain separate and unchanged except for shared admission limits. Full Docker integration, actual local inference, browser behavior, CI and Phase 14.9 acceptance are not established by static inspection.
