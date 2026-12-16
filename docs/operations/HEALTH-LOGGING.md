# Phase 13.12–13.13: Local health and operational logging

## API health contract

- `GET /api/health/` remains unchanged.
- `GET /api/health/live/` returns HTTP 200 and `{ "status": "ok" }` without dependency calls.
- `GET /api/health/ready/` checks PostgreSQL/pgvector and configured Redis cache. A failed database probe gives HTTP 503 `unavailable`; failed cache alone gives HTTP 200 `degraded`. All new health responses have `Cache-Control: no-store`. Optional feature availability is not guaranteed by readiness.
- Existing authenticated `/api/diagnostics/system-readiness/` is unchanged, including its schema. Its Keycloak/Ollama/Langflow probes are allowlisted local connectivity checks, not real authentication or inference.
- The API has no broker network access. Do not add it for monitoring. Broker PING and Celery activity are checked by the operator runner inside the worker container. Polling mode only verifies container state.
- Database statement timeout is inherited from the existing probe; connection acquisition and network failures can take longer. The public local readiness route is not intended for unrestricted internet exposure. Docker healthcheck uses liveness only (30s interval).

## Operational event contract

Dedicated `rag.operations` logger emits JSON lines with UTC timestamp, event, server-generated correlation ID and allowlisted fields only. HTTP events contain method, static route pattern when safe, status, and elapsed time. `http.completed` measures time to response creation (not completion of streaming body); `http.stream.closed` observes synchronous stream exhaustion, error or early close. An unstarted stream may have no closing event. Async streaming is not instrumented. HTTP 200 alone does not establish successful SSE completion.

`X-Request-ID` is generated server-side; inbound IDs are ignored. CORS exposes the response header. Worker ticks have independent correlation IDs; there is no durable request-to-job trace linkage. Successful ticks indicate a queue item was handled, not that the job succeeded. Empty ticks do not emit events. Worker marker is an atomic local `/tmp` observation written at task start/end; idle freshness 30s, running freshness 930s (covers existing hard task limit plus grace). It is best effort and not a distributed heartbeat or job success assertion. Container restarts and PID reuse can leave stale observations within these windows.

Covered Ollama provider exceptions inside `local_call` emit allowlisted failure classifications, never exception text. Circuit rejection and SDK/third-party logging are not comprehensively instrumented. The existing loggers and tracing settings are unchanged; this is not universal secret redaction. Do not upload raw Docker logs. DEBUG and full production security hardening remain outside this batch.

Docker JSON log rotation applies to backend and inherited generation/agent/Celery worker services: 10m max-size, 3 files. Other containers retain their previous configuration. Rotation may discard old logs and does not provide centralized retention or audit guarantees. Container recreation is needed to apply rotation. No new services, dependencies, schema changes or paid calls.

## Local acceptance

Run `scripts/operations/verify-health-and-logging.ps1` with `-Mode Activate`, `Verify`, then `Regression`. `Smoke` repeats only live checks. Keep the application idle. Activation preserves selected modes from the running backend and only recreates the backend and selected worker set. Use the existing private `.env` and backups. Do not use unrestricted `docker compose up` if Celery mode is selected.

Reports are saved outside Git under `%LOCALAPPDATA%/RagPlatform/phase13/batch07-*`: `live.json`, `worker.json` (Celery only), `events.json`, `resources.txt`. HTTP smoke verifies real local HTTP responses, unique IDs and unauthenticated diagnostics rejection; no login, inference or workflow call. It requires configured cache, database, Keycloak and Ollama to be reachable; Langflow status is observational. The log inspection extracts only matching operational events. Unit tests exercise required/optional failures, streaming and log allowlisting; no full outage or sustained load test is implied.

Local acceptance results to be appended after the actual runtime and regression checks.

## Verified local acceptance results

Date: 2026-12-09
Batch: Phase 13.12-13.13
Scope: Local development

### Automated verification

- Standalone operational logging tests: 4/4 passed
- Django operational integration tests: 10/10 passed
- Live HTTP acceptance checks: 10/10 passed
- Historical evaluation tests: 197/197 passed
- Frontend regression tests: 149/149 passed
- Django system check: passed
- Migration consistency: no changes detected
- Frontend production build: passed in 5.85 seconds
- Full development regression: passed

### Live operational acceptance

- Legacy health endpoint compatibility: passed
- Liveness endpoint: passed
- Readiness endpoint: passed
- PostgreSQL readiness: passed
- Configured Redis cache: passed
- Redis broker connectivity: passed
- No-store response headers: passed
- Unique server-generated correlation IDs: passed
- Anonymous diagnostics protection: passed
- Keycloak connectivity: passed
- Ollama connectivity: passed
- Langflow connectivity: passed
- Celery activity observation: passed
- Backend log retention: passed
- Celery log retention: passed
- Matching structured request events: 3/3
- Paid AI calls during live verification: none

### Operational observations

- Liveness request 1: 0.712 ms
- Liveness request 2: 0.893 ms
- Readiness request: 5.575 ms
- Keycloak connectivity: 723.19 ms
- Ollama connectivity: 191.83 ms
- Langflow connectivity: 187.45 ms
- Celery activity state: idle
- Celery activity age: 1.9 seconds
- Redis broker reachable: true

These are individual observations, not sustained latency
or concurrent workload measurements.

### Runtime resource snapshot

- Backend: 275.9 MiB
- Celery worker: 260.4 MiB
- Redis broker: 4.941 MiB
- Redis cache: 5.375 MiB
- Frontend: 54.89 MiB
- Langflow: 854 MiB
- Keycloak: 331 MiB
- PostgreSQL: 77.98 MiB
- Total sampled container memory: 1864.486 MiB
- Approximate total: 1.82 GiB

### Runtime configuration

- Agent cache backend: Redis
- Django Redis cache: enabled
- Rate limiting and quotas: enabled
- Backend database pooling: enabled
- Database pool maximum: 4
- AI resource management: enabled
- Background execution mode: Celery
- Celery database pooling: disabled
- Legacy polling workers: stopped

### Operational issues encountered

- Initial activation encountered memory allocation failure.
- Unrestricted Compose startup introduced mixed worker modes.
- The execution-mode guard correctly rejected mixed modes.
- Legacy workers were stopped.
- Runtime feature flags were restored explicitly.
- An early smoke test encountered backend connection refusal.
- Subsequent liveness and readiness checks passed.
- Langflow was initially unavailable during a probe.
- Repeat smoke confirmed all three local dependencies reachable.
- Full development regression subsequently passed.

### Limitations

- Local development acceptance only.
- Connectivity does not prove inference or workflow success.
- Real JWT login was not exercised by the smoke runner.
- Worker activity is not a continuous distributed heartbeat.
- Independent task correlation is not durable HTTP-to-job tracing.
- Structured logging protection covers allowlisted events.
- Existing third-party logs are not comprehensively redacted.
- Asynchronous and unstarted streams have limited coverage.
- Complete database wall-clock timeout is not guaranteed.
- Docker log rotation covers backend and worker services.
- Resource measurements are independent snapshots.
- Full concurrent workload and outage recovery remain untested.
- Django development server remains in use.
- Runtime configuration persistence remains unresolved.
- Raw operational reports remain outside Git.

### Next batch

Phase 13.14-13.15: Resource optimization, runtime
configuration persistence and scoped security hardening.
