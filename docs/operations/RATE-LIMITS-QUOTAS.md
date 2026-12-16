# Phase 13.7 - Request admission and quotas

## Scope

Optional supervised local-development controls. The flag `RAG_PHASE13_QUOTAS=0`
(default) retains legacy behavior. `RAG_PHASE13_QUOTAS=1` enables PostgreSQL-backed
admission on the Django HTTP API. No new container or Python dependency is needed.
The additive `core.0001_initial` migration creates `core_quota_counter` and its
unique owner/scope constraint. Do not fake the migration or reset the database.
Keep Redis embedding cache and Celery broker independent; neither holds quota state.

## Request limits (defaults)

| Scope | Per-owner fixed window |
|---|---:|
| General authenticated API | 300/minute |
| Chat (including streams and Langflow) | 20/minute |
| Streaming chat (additional limit) | 10/minute |
| Generation (direct and queued) | 5/minute |
| Durable agent submission | 5/minute |
| Document ingestion | 10/minute |
| Retrieval search | 20/minute |
| Retrieval/framework benchmark | 3/minute |
| Known paid-provider admissions | 10/UTC day |

A separate global known-paid-admission counter defaults to 50/UTC day. These
counts are attempts, not tokens, provider calls, invoice amounts or guarantees
of maximum spend. Explicit OpenAI generation/stream selections and configured
OpenAI embedding or legacy chat routes are counted conservatively. A rejected
request may already have consumed an earlier scope; no refund or auto retry.
External Langflow workflow internals, tracing exports (which have existing
separate limits), CLI commands, jobs already queued before activation, provider
calls within a single admission and future endpoints are not a measured budget.
Keep actual OpenAI credentials disabled when not needed. Configure provider-side
budgets and an eventual provider-call-level policy for real cost enforcement.

The throttle runs after authentication/permissions. Owner keys derive from the
configured issuer and authenticated subject, never a submitted owner field or
IP address. The key hash is not encryption. Counters store only hash/scope/window,
count and timestamp. Each scope uses a single atomic INSERT/ON CONFLICT UPDATE;
no process-local check-then-increment. UTC aligned fixed windows allow bursts
across a boundary. An old concurrent statement cannot reset a newer window.
Lowering a limit mid-window immediately denies when the count is above it.

## Workload admission

| Workload | Per owner | Global |
|---|---:|---:|
| Active queued/running generation jobs | 3 | 10 |
| Active durable agent runs (existing policy) | 2 | 10 |
| Active ingestion | 2 | 4 |
| Chat / streaming / Langflow synchronous calls | 2 | 4 |
| Direct synchronous generation | 1 | 1 |
| Synchronous benchmarks | 1 | 1 |

Document rows are limited to 100 and their recorded source bytes to 500 MiB per
owner, including failed/processing rows. This does not account for chunks,
embeddings, artifacts, character images, attachments or physical disk usage.
Generation and ingestion creation are serialized by short transaction advisory
locks; no database transaction is held during inference. Ingestion additionally
holds a session slot during validation/indexing and blocks deletion of processing
rows when enabled. An operator must inspect stale processing records after a
crash; this batch does not delete or reset them automatically. Existing agent
idempotency and active-run cap remain unchanged. Already accepted work is not
cancelled if a limit is lowered. Direct synchronous generation has independent
slots; it is not a unified inference semaphore with the background worker.

The chat, benchmark, ingestion and direct-generation slot guards use dedicated
PostgreSQL connections. For synchronous views they close on return/exception;
streaming responses close the slot on exhaustion, error, or response.close(),
including a disconnect before iteration. Closing the DB session releases its
locks. Database session loss during an ongoing provider call can release a slot
early; this is not a partition-tolerant distributed concurrency guarantee.
32 is the maximum configured slots per scope/level. The hash of a slot can
collide conservatively (false rejection). PostgreSQL has finite connections;
these limits are local defaults, not a capacity or denial-of-service guarantee.

The DB-claimed generation worker uses a private ContextVar while calling the
existing artifact view. This avoids double-counting an accepted job and prevents
an internal direct API invocation from taking a second external synchronous slot.
No client header, JSON field, force-authentication marker or owner role can opt
out of the HTTP rate limiter. Cancellation/approval routes and health are
exempt; existing authentication, ownership and state validation still apply.
Ordinary reads, including polling, remain subject to the general rate limit.

## Responses and failure policy

- Frequency rejection: HTTP 429, conservative Retry-After of the entire window
  (60 or 86400 seconds), not a precise countdown.
- Concurrent/queue admission rejection: HTTP 429 with suggested retry of 10
  seconds; finish/cancel work if still full.
- Document count/byte quota: HTTP 429 without Retry-After; remove documents.
- Counter/slot/admission DB failure or invalid quota configuration: fail closed
  with safe 503; never fall back to an evictable or per-process quota counter.
- The React shared API and chat stream error paths handle 429 with a bounded
  numeric Retry-After and never automatically resubmit an expensive request.
  CORS exposes Retry-After. Existing direct file download/validation handlers
  are not redesigned; they remain covered by the general API counter.
- This does not protect unauthenticated JWT/JWKS traffic, body parsing before
  authentication at the web server, or direct external services. Edge limits,
  production authentication hardening and capacity testing are separate work.

## Configuration and maintenance

See `.env.example` for the `RAG_QUOTA_*` keys. Keep private values in `.env`;
only the activation flag is interpolated from the PowerShell environment by
Compose. Values must be positive bounded integers. Existing agent caps are
hard-coded in its original admission path. `quota_maintenance` validates the
configuration. The counters reuse one row per owner/scope, but owner count
can grow; explicit `quota_maintenance --prune` removes at most 1000 rows older
than seven days, not active windows. Run maintenance periodically as an operator;
no new scheduler is installed. Do not truncate counters as a recovery action.

## Local verification and recovery

Keep all UI clients idle during activation, mode switches and tests. Verify a
recent private database backup before applying the additive migration. The
source is bind-mounted, so no new image build is necessary. Use the runner:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-rate-limits.ps1 -Mode Activate
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-rate-limits.ps1 -Mode Verify
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-rate-limits.ps1 -Mode Regression
```

Activation preserves the running cache mode and supervised worker mode, applies
only the new core migration, recreates backend, and restarts the selected idle
workers to load bind-mounted code. Never start both Celery and polling workers.
The private `.env` is unchanged; future recreation from another terminal can
restore the default flag unless you explicitly persist the setting. Targeted
checks use the isolated Django test database; preflight refuses an existing
`test_ragdb`. The new tests explicitly enable the limiter while old regression
suites run with the flag off for baseline compatibility. The live smoke calls
only the internal `me` view with synthetic authenticated identities, no AI or
private retrieval; it removes only its own counter keys. It compares 20 warm
internal API calls with and without PostgreSQL counters, not full HTTP/JWT latency.
`-Mode Smoke` reruns just the live smoke; no paid provider request is sent.

To disable the limiter while retaining its counters and schema:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-rate-limits.ps1 -Mode Disable
```

If persisted, also restore `RAG_PHASE13_QUOTAS=0` in the private `.env`. Do not
reverse a migration, delete volumes or clear the broker as a runtime rollback.
No production acceptance, live Keycloak quota rejection, sustained concurrent
load, or external provider budget assurance is implied by these local checks.

## Verified local acceptance results

Date: 2026-12-09
Batch: Phase 13.7
Scope: Local development

### Verification

- Backend quota tests: 25/25 passed
- Generation and background task tests: 32/32 passed
- Historical evaluation tests: 197/197 passed
- Frontend regression tests: 149/149 passed
- Live acceptance checks: 7/7 passed
- Full development regression: passed
- Django system check: passed
- Migration consistency: passed
- Frontend production build: passed

### Live acceptance

- First two requests allowed: passed
- Third request rejected: passed
- Other owner remains allowed: passed
- Retry-After response: passed
- Durable PostgreSQL counter: passed
- Raw owner identity excluded from counter keys: passed
- Synthetic counter cleanup: passed

### Performance

| Measurement | Median latency ms |
|---|---:|
| Quotas disabled | 0.073371 |
| Quotas enabled | 2.956111 |
| Median difference | 2.882740 |

- Samples per configuration: 20
- Automatic AI calls: none
- Benchmark scope: direct internal authenticated API view

### Resources

- Backend: 285.1 MiB
- Celery worker: 356.1 MiB
- PostgreSQL: 88.7 MiB
- Redis broker: 8.965 MiB
- Redis cache: 8.383 MiB
- Total sampled container memory: approximately 2.02 GiB
- Additional Redis service: not required

### Limitations

- Local development acceptance only.
- Keycloak login and full HTTP latency were not benchmarked.
- Paid provider admission counts are not financial spending caps.
- Sustained production throughput is not established.
- Resource measurements are snapshots, not peak utilization.
- Session lock guarantees depend on database connectivity.
- Quotas remain optional and disabled by default.
- Raw benchmark reports remain outside Git.

### Next batch

Phase 13.8-13.9: PostgreSQL optimization and connection pooling.

Preserve owner isolation, quota atomicity, advisory locks,
durable background execution and retrieval correctness.
