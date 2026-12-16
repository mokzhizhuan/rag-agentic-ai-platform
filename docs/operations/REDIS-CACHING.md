# Phase 13.2–13.3: optional Redis cache

Local trusted development only. The existing SQLite path and Django default
LocMemCache stay default. Redis is a disposable cache, not a queue broker.
Do not publish its port or attach untrusted containers to phase13_cache.
The dedicated internal network includes backend and agent-worker only (plus
Redis). The default Redis ACL permits only namespaced cache commands; no
password/TLS is configured, so it is not suitable for production or untrusted
local administrators. Embeddings can carry sensitive information even when
raw text is absent. Production authentication/TLS and image digest pinning
remain deployment-hardening work. Do not use this instance for Celery.

## Activation (PowerShell)

Finish active jobs and ingestion before rebuilding/recreating services.
Use the existing .env and secrets; do not overwrite them.

```powershell
$env:RAG_AGENT_CACHE_BACKEND = 'redis'
$env:RAG_PHASE13_DJANGO_CACHE = '1'
docker compose --profile phase13-cache config --quiet
docker compose --profile phase13-cache up -d --wait redis-cache
docker compose build backend agent-worker generation-worker
docker compose --profile phase13-cache up -d --no-deps backend agent-worker generation-worker
```

The environment overrides apply to this terminal and recreated containers;
for persistent opt-in, edit only the two corresponding .env settings after
verification. Existing RAG_AGENT_EMBED_CACHE eligibility is unchanged:
agent-worker defaults to enabled, backend defaults to disabled. The test
runner explicitly enables caching for synthetic calls only. MCP children
receive the backend selector alongside existing trusted cache configuration.
Redis still requires the original valid private tmpfs root. No owner-wide
retrieval restrictions are removed. OpenAI and unscoped calls bypass caching.

## Semantics

Redis binary vectors are keyed by the existing SHA-256 owner/provider/model/
endpoint/epoch/query identity. This is not encryption. Atomic Lua enforces
64 entries globally per namespace; each entry has a 120-second non-renewing
logical TTL using Redis server time, with whole-key expiry and expired-entry
cleanup on writes. Redis eviction can cause earlier misses. Epoch changes
make prior keys unreachable but do not immediately erase them. No responses,
retrieved passages or raw queries are stored. Cache failure falls back to the
existing private SQLite path; failed writes reuse the computed vector without
repeating inference. The Django alias phase13_shared is JSON-only and opt-in;
no existing consumers are switched to it. Alias clear() is deliberately not
permitted by ACL. The alias is not a general-purpose durable store.

## Verification and regression

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-redis-cache.ps1 -Mode Verify
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-redis-cache.ps1 -Mode Regression
```

Verify performs mock-based wrapper tests and a live synthetic two-container
benchmark against Ollama with isolated Redis/SQLite namespaces. The peer
must read within TTL and must not invoke inference. It cleans only synthetic
Redis keys; unexpected termination leaves them to expire. A resource snapshot
is not peak monitoring. The existing full regression runs with Redis disabled
for legacy suites and includes new mocked Redis tests. It requires the same
private historical fixture as Phase 12. Keep raw output private. Record
measured results and review before commit. No live MCP retrieval or actual
Redis server stop/restart is included; outage is a real connection refusal
in an isolated process. Existing MCP and retrieval security regressions must
still pass. No migrations, new API routes, or frontend changes.

## Disable / rollback configuration

```powershell
$env:RAG_AGENT_CACHE_BACKEND = 'sqlite'
$env:RAG_PHASE13_DJANGO_CACHE = '0'
docker compose up -d --no-deps backend agent-worker generation-worker
docker compose --profile phase13-cache stop redis-cache
```

If values were persisted in .env, restore those too. No volumes are removed.
For source rollback before commit, review `git apply -R --check` and use
`git apply -R` on the exact patch only if no intervening changes conflict.

## Verified local acceptance results

Date: 2026-12-09
Batch: Phase 13.2-13.3
Scope: Local development

### Infrastructure

- Redis 7.4 Alpine: healthy
- Python redis dependency: 6.4.0
- Dedicated internal cache network
- No published Redis host port
- Container memory limit: 128 MiB
- Redis cache memory limit: 32 MiB
- Observed Redis memory usage: 14.35 MiB
- Django system check: passed

### Automated verification

- Targeted cache tests: 32 passed
- Owner-specific key isolation: passed
- Cache epoch isolation: passed
- TTL expiration: passed
- Individual entry expiration: passed
- Bounded cache capacity: passed
- Redis ACL negative checks: passed
- Connection refusal fallback: passed
- Django shared cache alias: passed
- Cross-container embedding reuse: passed
- Vector fingerprint equality: passed

### Performance

Provider: Ollama
Embedding model: nomic-embed-text
Dimensions: 768

| Operation | Latency ms |
|---|---:|
| Uncached embedding median | 84.519 |
| SQLite cache miss | 92.601 |
| SQLite cache hit median | 1.146 |
| Redis cache miss | 93.051 |
| Redis cache hit median | 1.538 |
| Cross-container Redis hit | 1.666 |

- SQLite speedup: approximately 73.77x
- Redis speedup: approximately 54.94x
- Redis latency reduction: approximately 98.18%
- Cache hit samples: five per implementation
- Configured TTL: 120 seconds
- Embedding capacity: 64 entries per namespace

### Regression

- Full development regression completion marker: passed
- Django system check: passed
- Migration consistency: passed
- Frontend TypeScript compilation: passed
- Vite production build: passed

### Limitations

- Local development acceptance only.
- Live MCP end-to-end Redis latency not measured.
- Sustained concurrent load not measured.
- Memory usage is a snapshot, not peak consumption.
- Failure testing used isolated connection refusal.
- Actual Redis service shutdown recovery not tested.
- Redis is a trusted local cache without password or TLS.
- SQLite remains the default optional fallback.
- Raw benchmark reports remain outside Git.

### Next batch

Phase 13.4-13.6: Celery and background task engineering.

Keep the task broker separate from the eviction-enabled
Redis cache. Preserve PostgreSQL job state, owner isolation,
cancellation, durable execution and duplicate prevention.
