# Phase 13.4-13.6: optional Celery background execution

## Design

PostgreSQL is the authoritative queue and state store. The existing authenticated
submission, cancellation, approval, ownership and artifact APIs are unchanged.
Celery does not receive job identifiers, prompts, attachments or owner identities.
One embedded local Beat scheduler publishes two short-lived JSON wake-up tasks
(2-second intervals, 6-second expiry). Each task asks the appropriate existing
PostgreSQL queue to claim and execute at most one item. Lost wake-ups are harmless:
the next tick rediscovers queued work and settled approval boundaries. This is a
DB-backed polling/wake-up design, not a per-job message/outbox implementation.

The dedicated Redis broker has no published port and is on a separate internal
network, with AOF persistence (every second), 32 MiB Redis memory target,
128 MiB container memory ceiling and noeviction. Never point Celery at redis-cache.
AOF is not a substitute for database backup. A broker outage leaves queued jobs
in PostgreSQL; it does not authorize replay of an uncertain provider call.

The worker uses prefork concurrency 1, no prefetch, JSON only, no task results,
no remote control, early acknowledgement, no task retries, a soft timeout of
840 seconds and a hard timeout of 900 seconds. These time limits apply only to
Celery, not the legacy polling workers. Beat is embedded for one local worker;
do not scale replicas with embedded Beat. Expired ticks can accumulate in Redis
while a worker is busy; noeviction limits broker memory and old ticks expire on
consumption, not necessarily while stored. PostgreSQL remains authoritative.

Both generation execution modes use the same PostgreSQL session advisory lock
(1101003,3). Only a lock holder may mark previous running generation jobs failed
and claim new queued jobs. A recovered failed job is not requeued. Late updates
cannot overwrite a recovered terminal job. Durable agents retain their existing
advanced admission lock and checkpoint rules. No inference is automatically
retried after an uncertain interruption. Duplicate ticks may claim different
queued jobs but do not replay terminal jobs. This is not a distributed exactly-
once guarantee: database session loss during an in-flight provider request can
release admission early, and an artifact can exist without a completed job record.
Run only one supervised mode; reconcile uncertain records manually.

Generation cancellation remains best effort: queued cancellation prevents
execution, a running request can finish and preserve its artifact. Agent
cancellation remains cooperative at existing execution boundaries. Hard timeout
or forced process loss may leave uploads or artifacts for manual review.
No automatic destructive cleanup or requeue is introduced.

## Local operation (Windows PowerShell)

Close UI workloads and keep the application idle during mode changes/testing.
The default remains polling. From the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-celery-dispatch.ps1 -Mode Activate
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-celery-dispatch.ps1 -Mode Verify
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-celery-dispatch.ps1 -Mode Regression
```

Activate preserves current cache settings, builds images, starts the broker,
checks idle again, stops legacy workers, and starts the Celery worker. It does
not edit .env. Do not use a generic `docker compose up` while Celery is active:
that can start the legacy services using their default polling configuration.
The shared admission locks are a second line of defense, not permission to mix
modes. Application containers use local trusted credentials; the broker has no
password or TLS and is not suitable for untrusted/production network access.

Verify runs isolated test_ragdb tests and a real synthetic local Ollama Word
job followed by a durable calculator objective. The tests simulate timeout and
uncertain recovery; they do not kill a live worker. The live test uses internal
API authentication, not a real Keycloak login. Synthetic records and artifacts
are retained; report files are private under LOCALAPPDATA. A live model failure
is reported as a failure, not converted into a successful transport result.
Mode Smoke reruns only the live benchmark, not the deterministic suite.
The resource snapshot is not a peak measurement. The prior worker baseline
(955.264 ms queue wait, 81505.225 ms execution) is one sample, not a controlled
multi-run comparison. Broker shutdown/reconnect, hard-kill, sustained load and
production security remain separate acceptance work.

The existing historical regression fixture may need restoring after backend
recreation. Use -HistoricalBundle with its approved private path if needed.

## Return to the existing polling workers

When idle:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/verify-celery-dispatch.ps1 -Mode RestorePolling
```

The command stops Celery before starting the legacy workers and retains the broker
volume. No database or media volume is removed. For an interrupted active run,
inspect worker state first; do not force a mode switch or automatically replay
uncertain work. Restart the same supervised worker to let existing recovery
rules settle the records before switching. Redis cache remains independent.
The original readiness diagnostics identify legacy polling PID 1 commands only;
Celery-specific monitoring is deferred to the later health/observability batch.

## Verified local acceptance results

Date: 2026-12-09
Batch: Phase 13.4-13.6
Scope: Supervised local development

### Infrastructure

- Dedicated Redis broker: healthy
- Redis embedding cache: healthy
- Celery worker: running
- Original generation and agent workers: stopped
- Python dependency consistency: passed
- Redis broker host port: not published
- PostgreSQL remains authoritative for job state

### Live generation benchmark

- Provider: Ollama
- Output format: Word
- Final status: completed
- Queue wait: 684.922 ms
- Execution duration: 98959.530 ms
- Total duration: 99644.452 ms
- Acceptance checks: 8/8 passed
- Artifact existence and ownership: verified
- Exact prompt and owner identity: verified

### Live durable agent benchmark

- Final status: completed
- Queue wait: 2782.794 ms
- Execution duration: 17504.865 ms
- Total duration: 20287.659 ms
- Acceptance checks: 8/8 passed
- Answer present: verified
- Checkpoint cleared: verified
- Single running event: verified
- Owner identity and exact objective: verified
- No private source access: verified

### Comparison with Phase 13.1

| Generation metric | Polling worker | Celery |
|---|---:|---:|
| Queue wait ms | 955.264 | 684.922 |
| Execution ms | 81505.225 | 98959.530 |
| Total ms | 82460.489 | 99644.452 |

Observed queue wait reduction: approximately 28.30 percent.
Observed total duration increase: approximately 20.84 percent.

These are individual benchmark observations and do not establish
a statistically reliable performance improvement.

### Resource measurements

- Celery worker benchmark snapshot: 277.4 MiB
- Redis broker benchmark snapshot: 9.461 MiB
- Redis cache benchmark snapshot: 13.12 MiB
- Total sampled container memory: approximately 1.90 GiB

Later runtime snapshot:

- Celery worker: 275.2 MiB
- Redis broker: 8.969 MiB
- Combined worker infrastructure: 284.169 MiB

Earlier Batch 2 polling workers: 413.8 MiB combined.
Observed difference: 129.631 MiB lower.

Snapshots were taken at different times and do not establish
peak memory savings under equivalent workloads.

### Regression

- Generation and background task suite: 32 passed
- New background task tests: 14
- Historical evaluation suite: 197 passed
- Frontend regression tests: 148 passed
- Full development regression completion marker: passed
- Django system check: passed
- Migration consistency: passed
- Frontend production build: passed
- Python pip check: passed

### Limitations

- Local development acceptance only.
- Live benchmarks used synthetic internal API identities.
- Keycloak login was not exercised in the live benchmarks.
- Synthetic benchmark artifacts remain in local storage.
- Running provider cancellation remains best effort.
- Actual broker outage and forced Celery termination recovery
  have not been demonstrated by the live benchmark.
- Sustained concurrent workload capacity is not established.
- Exactly-once distributed execution is not guaranteed.
- Broker authentication and TLS remain deployment concerns.
- Embedded scheduler must remain a single instance.
- Existing polling mode remains the default configuration.
- Celery-specific diagnostics require further development.
- Raw benchmark reports remain outside Git.

### Next batch

Phase 13.7: Rate limiting and quotas.

Preserve owner isolation, authoritative PostgreSQL job state,
optional Redis caching and optional Celery execution.
