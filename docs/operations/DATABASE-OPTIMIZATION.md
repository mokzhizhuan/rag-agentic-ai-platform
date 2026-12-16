# Phase 13.8-13.9: database optimization and bounded pooling

Local development, optional API-only pooling. PostgreSQL remains authoritative.

## Query inventory and changes

| Query | Added B-tree index |
|---|---|
| Ready documents for owner/provider/model | kb_owner_status_model_idx |
| Owner document list | kb_owner_created_idx |
| Generation queue claim by status/cancel/id | gen_queue_claim_idx |
| Generation owner active count | gen_owner_status_idx |
| Generation owner history | gen_owner_created_idx |
| Agent queue claim by status/created | agent_status_created_idx |
| Agent owner active count | agent_owner_status_idx |
| Agent owner history | agent_owner_created_idx |
| Conversation owner history | conv_owner_updated_idx |

Existing single-column indexes and unique constraints remain untouched; removal requires production workload evidence. Existing quota counter unique and updated_at indexes already support its lookup and maintenance. The existing explicit quota_maintenance --prune operation remains unchanged. Semantic search joins document metadata using select_related to avoid per-result lookups. Exact cosine order and owner/provider/model predicates remain unchanged. Variable-dimension embeddings prevent a single conventional dimension-specific HNSW/IVFFlat index; approximate indexing is deferred pending model-specific evaluation on a representative larger corpus. No ANN recall or speedup is claimed.

## Pool

RAG_DB_POOL=1 enables Django's psycopg pool in the API backend only; workers explicitly remain direct. RAG_DB_POOL_MAX defaults to 4, range 1-8 per process; minimum 1, acquisition timeout 5 s, max waiting 16, idle 60 s, lifetime 900 s. CONN_MAX_AGE=0 and CONN_HEALTH_CHECKS=True. Pool reset defensively releases session advisory locks; application session locks already use dedicated direct connections, not pooled ORM sessions. Transaction advisory locks still follow transaction scope. No transaction-pooling proxy, no AI replay. Pool checkout failure may fail the request; no silent retry of a mutating request. Pool cap is not a whole-database connection cap. Direct lock sessions and other services are additional connections. Pooling is disabled by default; activation does not persist private .env changes.

## Local acceptance sequence

Keep the app idle, have a verified private database backup and use the existing supervised worker mode. Apply patch, run scripts/operations/verify-database-indexes.ps1 -Mode Baseline before migrations, then Activate, Verify, Regression. Baseline and Verify reports are stored outside Git in LOCALAPPDATA/RagPlatform/phase13/batch05-*. Verify compares direct and pooled connections after migration. Reports include only sanitized plan node information, aggregate row counts and timings, not owner IDs, embeddings or SQL text. Query plans are read-only EXPLAIN ANALYZE on the local corpus. A sequential scan may be optimal for small tables. Benchmark uses 20 sequential checkout/query/return measurements per mode; no HTTP, Keycloak or AI inference. Exact vector comparison is skipped if no eligible sampled chunk exists. The benchmark does not exercise actual database outage, sustained concurrent request load or production query distributions. It checks transaction lock release, dedicated session lock isolation, pooled reset, pool saturation and checkout after closing one physical connection. Regression explicitly disables pooling for historical isolated tests; live pool smoke is separate. Disable mode recreates only the backend without pooling and retains indexes, database volumes and other services. Index migrations are additive; do not reverse migrations without review. Index creation may briefly block writes; perform only on idle local system.

## Verified local acceptance results

Date: 2026-12-09
Batch: Phase 13.8-13.9
Scope: Local development

### Verification

- Database configuration tests: 5/5 passed
- Baseline acceptance checks: 7/7 passed
- Direct connection checks: 7/7 passed
- Pooled connection checks: 11/11 passed
- Three additive migrations: applied
- Nine composite indexes: installed
- Frontend regression tests: 149/149 passed
- Full development regression: passed
- Frontend production build: passed
- Python dependency consistency: passed

### Connection performance

| Metric | Baseline | Direct | Pooled |
|---|---:|---:|---:|
| Median latency ms | 11.746043 | 10.653318 | 0.812025 |
| P95 latency ms | 19.952770 | 12.322193 | 1.187554 |
| Distinct sessions | 20 | 20 | 2 |
| Samples | 20 | 20 | 20 |

Observed direct-to-pooled median speedup: approximately 13.12x.
Observed median latency reduction: approximately 92.38 percent.

These measurements cover connection checkout and SELECT,
not overall application or AI inference latency.

### Query execution measurements

| Query | Baseline ms | Direct ms | Pooled ms |
|---|---:|---:|---:|
| Active agent lookup | 0.687 | 0.036 | 0.059 |
| Agent queue | 0.092 | 0.043 | 0.039 |
| Conversations | 0.371 | 0.301 | 0.039 |
| Exact vector retrieval | 2.099 | 0.473 | 0.407 |
| Active generation lookup | 0.040 | 0.021 | 0.017 |
| Generation queue | 0.096 | 0.032 | 0.031 |
| Ready documents | 0.852 | 0.269 | 0.071 |

Query timing differences cannot be attributed exclusively
to new indexes or pooling. Existing indexes and sequential
scans remain appropriate for the current small corpus.

### Database safety

- Pool capacity enforcement: passed
- Physical connection reuse: passed
- Closed connection recovery: passed
- Session advisory lock cleanup: passed
- Dedicated lock preservation: passed
- Transaction lock isolation: passed
- Transaction lock release: passed
- Exact retrieval equivalence: passed

### Data integrity

Row counts remained unchanged:

- Knowledge documents: 12
- Knowledge chunks: 86
- Conversations: 30
- Generation jobs: 7
- Durable agent runs: 59

### Resource snapshot

- Backend: 275 MiB
- Celery worker: 348.5 MiB
- PostgreSQL: 89.8 MiB
- Redis broker: 8.922 MiB
- Redis cache: 8.426 MiB
- Total sampled container memory: approximately 1.87 GiB
- Additional infrastructure containers: none

### Limitations

- Local development acceptance only.
- Connection pooling is restricted to the API backend.
- Pool capacity is configured per process.
- Celery and polling workers remain unpooled.
- Full database outage recovery remains unverified.
- Exact vector retrieval tested for one owner/provider/model.
- HNSW and IVFFlat benchmarking deferred.
- Representative large-corpus index benefits remain unverified.
- Sustained concurrent production load remains untested.
- Resource snapshots do not establish peak memory usage.
- Raw benchmark reports remain outside Git.

### Next batch

Phase 13.10-13.11: AI resource management and failure recovery.

Preserve owner isolation, retrieval quality, database locks,
quota enforcement and durable task execution.
