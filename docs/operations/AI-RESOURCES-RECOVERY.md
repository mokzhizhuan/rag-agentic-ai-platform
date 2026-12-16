# Phase 13.10-13.11: AI resources and recovery

Optional local inference admission (`RAG_AI_RESOURCES=1`) uses a dedicated
read-only autocommit PostgreSQL session and advisory lock (1101003,90). This
is independent of ORM pooling, quota slots and durable worker admission.
Keep the app idle when switching modes. One covered local operation at a time
across backend, workers and trusted MCP knowledge subprocesses sharing ragdb.
A bounded wait defaults to 5 seconds. Database admission errors fail closed.
There is no transaction held over inference. Closing the dedicated connection
releases the lock. Database disconnection can release a slot while inference
continues; this is not partition-tolerant or a hardware-level scheduler.

## Coverage

- Custom Python chat and artifacts that call it, knowledge embeddings.
- Advanced and multi-agent direct Ollama requests.
- LangChain invoke/stream, LCEL generation and query embeddings.
- LlamaIndex generation and query embeddings.
- Trusted MCP knowledge subprocess receives only allowlisted nonsecret guard
  settings and retains its own read-only ORM configuration. The known Django
  pool option is recognized but never forwarded to the child.
- Langflow workflow service, external Ollama users, standalone evaluation SDK
  scripts and other direct provider consumers are outside this enforcement.
  Do not run those concurrently on constrained hardware. No global claim.

## Failure policy

Direct local HTTP calls have configurable connect/read inactivity timeouts,
keep-alive and at most two retries of explicit Requests ConnectTimeout only
(default one, 0.2/0.4 second backoff). No read timeout, generic connection
error, HTTP error or partial stream is replayed. SDK calls are not wrapped in
retry loops. LangChain OpenAI chat and embeddings explicitly disable SDK
retries, including in disabled resource mode. Existing explicit structured
spreadsheet HTTP 400 schema compatibility fallback is unchanged. No new
provider fallback, paid retry, or automatic model warm-up is added. A
truncated direct Ollama stream fails when enabled. Stream lock lifetime ends
on exhaustion, exception or explicit close. Existing cancellation and durable
recovery policies remain unchanged; provider-side cancellation is best effort.

Process-local circuit opens after three classified availability failures by
default, waits 30 seconds, allows a half-open probe, closes on success or
reopens on another availability failure. It is not shared between processes,
resets on process restart and is short-lived in MCP children. HTTP 429/5xx,
connection and timeout errors count; configuration/validation errors and
admission contention do not. SDK error classification is best effort.

Default keep-alive is 60 seconds for direct local requests and covered chat
SDKs. This is a hint to Ollama, not a guarantee of unloading. Embedding SDK
lifecycle and timeout options differ; no universal timeout/keep-alive claim.
Read timeouts are inactivity limits, not total wall-clock deadlines. Actual
MCP and Celery outer execution limits remain in force. No automatic GPU memory
threshold or eviction policy is enforced; host and model inventory reports
are observational. No additional dependencies, migrations or containers.

## Operator workflow

Run scripts/operations/verify-resource-recovery.ps1 with Activate, Verify, Regression in
that order. Disable returns to the optional off mode; no data deletion.
Runtime flags apply to recreated services; private .env is not modified.
Verify runs isolated unit tests, real PostgreSQL cross-process admission,
synthetic circuit transitions and one local Ollama embedding and short chat.
It records only aggregate model bytes, timings, boolean checks, Docker/host
memory snapshots and optional GPU metrics in a private LOCALAPPDATA folder.
No user documents, paid calls or application data writes. Regression retains
legacy off mode and adds the resilience unit suite. No production outage or
forced worker termination is performed. Actual host memory and GPU limits,
SDK live paths, Langflow and sustained workloads require further acceptance.

## Verified local acceptance results

Date: 2026-12-09
Batch: Phase 13.10-13.11
Scope: Local development

### Verification

- AI resilience unit tests: 10/10 passed
- Live acceptance checks: 8/8 passed
- Quota regression tests: 25/25 passed
- Database configuration tests: 5/5 passed
- Historical evaluation tests: 197/197 passed
- Frontend regression tests: 149/149 passed
- Django system check: passed
- Migration consistency: passed
- Frontend production build: passed
- Full development regression: passed

### Live acceptance

- Cross-process inference capacity: passed
- Admission slot release: passed
- Circuit breaker opening: passed
- Half-open recovery probe: passed
- Circuit breaker closing: passed
- Live Ollama chat: passed
- Live Ollama embedding: passed
- Ollama model inventory: passed

### AI performance

- Chat duration: 8015.074 ms
- Embedding duration: 3883.115 ms
- Embedding dimensions: 768
- Loaded models: 2
- Reported model allocation bytes: 3271399831
- Reported VRAM allocation bytes: 2683431812
- Paid AI calls during benchmark: none

These are individual observations and do not establish
average inference performance or peak resource consumption.

### Verified configuration

- Connection timeout seconds: 10
- Read inactivity timeout seconds: 180
- Admission wait seconds: 5
- Connection-timeout retries: 1
- Circuit breaker failure threshold: 3
- Circuit breaker cooldown seconds: 30
- Model keep-alive seconds: 60

### Resource snapshot

- Total visible physical memory: 7730500 KiB
- Free physical memory: 808000 KiB
- GPU memory capacity: 4096 MiB
- GPU memory occupied: 2693 MiB
- GPU utilization at sampling: 0 percent
- Backend memory: 271 MiB
- Celery worker memory: 369.7 MiB
- PostgreSQL memory: 88.75 MiB
- Redis broker memory: 8.801 MiB
- Redis cache memory: 9.109 MiB
- Total sampled container memory: approximately 1.90 GiB

### Windows compatibility

- Corrected Python command quoting in the PowerShell
  activation runner for Windows PowerShell 5.1.
- Subsequent live verification and regression passed.

### Limitations

- Local development acceptance only.
- Circuit breaker state remains process-local.
- Inference admission covers integrated application paths.
- External Langflow workflows remain outside enforcement.
- Standalone evaluation SDK calls remain outside enforcement.
- Live framework-specific SDK calls were not exercised.
- Live pooled MCP subprocess execution remains unverified.
- Circuit breaker failures were synthetic.
- Actual provider outage recovery remains unverified.
- Resource monitoring is observational.
- Automatic memory-based admission is not implemented.
- Sustained concurrent load remains untested.
- Raw benchmark reports remain outside Git.

### Next batch

Phase 13.12-13.13: Health checks, structured logging
and operational monitoring.
