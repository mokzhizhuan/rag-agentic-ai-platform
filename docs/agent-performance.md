# Phase 11.11 — Agent performance and caching

Baseline: `3e23b0e4a5647efee6cc1286b22f31db7122e342`.

## A–J implementation and boundaries

- **A/B: profiling.** Durable tool measurements add safe numeric stages: MCP spawn (Popen only), discovery (includes child import/startup and handshake), RPC (includes Django, retriever import, embedding and SQL), scope query, embedding total, inference, cache lookup, vector query, and parent scope recheck. Stage measurements overlap; do not sum them. No raw inputs/results are recorded. A private per-call sidecar carries only the allowlisted child metrics; MCP schemas, one-call rule, timeouts and process cleanup are unchanged.
- **C/D: embedding reuse.** The durable worker enables a 64-entry, 120-second TTL cache by default. A private per-parent `/dev/shm` directory (0700) shares a standard-library SQLite database between trusted one-shot child processes. No Redis, service, network endpoint or dependency. Cache keys hash authenticated owner, provider, model name, endpoint, epoch and exact validated query. Only local Ollama query vectors are cached; no raw text, passages, answers, decisions, failures or negative retrieval results are cached. Binary double representation preserves vector precision. The main DB is capped at 1024 4096-byte pages; journal and filesystem overhead are additional. Vectors over 4096 dimensions and invalid vectors are not cached. Cache errors fall back to normal inference, not another tool transport. Ordinary LangChain retrieval outside the closed agent registry is uncached.
- **E: freshness.** Re-run the actual authorized SQL query on every call. Document additions, updates, ownership/status changes and deletion therefore do not require invalidating the embedding itself. Existing independent source rechecks, publication guard, approval digest and execution accounting are not bypassed. No whole-result cache is introduced: revalidating only existing hits cannot establish that newly inserted evidence would not change the top-k. Model-tag replacement requires a worker restart or epoch change; the name is not a content digest. Expired entries are ineligible immediately, and deleted when encountered or on subsequent writes; this is not a guaranteed secure erasure deadline.
- **F: database query.** Project only the passage fields and computed distance from pgvector; do not transfer each stored vector or unrelated document fields to Python. Keep exact cosine ordering, primary-key tie-break, scope and similarity filtering. No approximate vector index for this small variable-dimension corpus; no migrations.
- **G: scheduling.** Idle worker interval remains 2 seconds by default. Operator may configure 0.5–5 seconds; invalid/nonfinite values fall back to 2. Shared advisory admission lock, approval lifetime and recovery are unchanged. Lower polling can increase idle DB load; measure before enabling.
- **H: memory.** Do not preload models, change Ollama residency, increase Docker memory or evict unrelated models. Inspect `ollama ps` and `docker stats --no-stream`. Model loading, model switching and CPU/GPU scheduling are distinct from cache cold/warm. The cache is temporary shared memory, may be swapped by the host, and is not a privileged-attacker boundary. Normal process exit removes its directory; abnormal termination can leave residual tmpfs files until container teardown. Do not expose `/dev/shm` to other users/containers. Disable the cache if derived vectors are not permitted in local temporary storage.
- **I: benchmark.** `agent_perf_benchmark` is an administrator-only read-only management command. It resolves the owner from an explicitly selected ready local document, searches that owner's full knowledge base using the closed registry, runs 2–5 uncached requests then 3–6 cache-enabled requests, and reports measured samples, hit median and exact retrieved-passage equality without emitting query/owner/passage text. It creates no AgentRun/approval and does not measure queued/HITL latency; run only against your synthetic fixture as a trusted administrator, with no active agent/generation work. It uses a separate process cache, not the running worker's cache. Compare native and MCP separately if desired; no automatic fallback. Uncached group warms the model; cache-cold is NOT model-cold. Use `ollama ps` before each benchmark and wait for natural unload if a model-cold sample is needed; do not force-stop models used by other tasks.
- **J: regression.** 23 new standalone tests (including actual subprocess cache reuse) and 5 new Django/MCP integration tests. Live measurements and full Docker regression remain mandatory.

## Operator controls

Optional `.env` settings (do not commit `.env`):

```dotenv
RAG_AGENT_EMBED_CACHE=1
RAG_AGENT_CACHE_EPOCH=1
RAG_AGENT_IDLE_POLL_SECONDS=2
```

`0` disables caching, not profiling. Recreate only `agent-worker` with `docker compose up -d --no-deps --force-recreate agent-worker` after changing worker environment, when no active runs/open approvals. Worker restart creates a new cache; epoch change also separates keys. Backend streaming remains uncached by default. Do not set private MCP sidecar/directory environment variables yourself.

## Benchmark

Find the synthetic Atlas document ID with the read-only Django shell query in INSTALL.md. Run `python manage.py agent_perf_benchmark --owner-document-id ID --question "Project Atlas database technology, authentication service, equipment cost per unit" --repeats 3 --transport mcp` inside backend. Compare exact passage equality, cache states, measured embedding inference and hit/uncached medians. Expect one initial miss and three hits if shm is available, the fixture is unchanged and requests complete within TTL. No numerical speedup is guaranteed. Actual model runtime and Docker performance must be measured on the target machine.

## Dashboard

AI Observability → Show agent metrics → Refresh agent metrics. The performance breakdown shows cache state counts and per-stage mean timings over recorded dispatches, not a lifetime cache counter. Expand recent traces for individual measurements. Old runs have no artificial timing or cache states. Existing cloud metadata exports and RAGAS/fixture scoring remain unchanged.
