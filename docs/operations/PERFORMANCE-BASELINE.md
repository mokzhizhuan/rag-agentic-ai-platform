# Phase 13.1 - Production AI Engineering Performance Baseline

## Checkpoint

- Batch: 1
- Date: 2026-12-09
- Baseline commit: c606f1a38e4b3d25cf7701b9c7ccada853d7a58e
- Scope: Local development performance profiling
- Status: Accepted within documented limitations

## PostgreSQL

- Fresh connection median: 15.677 ms
- Reused connection median: 0.295 ms
- Ready document count median: 0.828 ms
- Knowledge chunk count median: 0.635 ms
- Generation queue query median: 1.176 ms
- Agent queue query median: 1.574 ms
- Django CONN_MAX_AGE: 0
- Django cache backend: LocMemCache

## Embeddings

- Provider: Ollama
- Model: nomic-embed-text
- Dimensions: 768
- First observed embedding: 4876.559 ms
- Single embedding median: 56.580 ms
- Batch of four median: 101.829 ms

## SQLite embedding cache

Initial direct live benchmark:

- Uncached median: 95.603 ms
- Cached median: 1.167 ms
- Speedup: 81.92x

Isolated temporary SQLite benchmark:

- Uncached median: 127.035 ms
- Cached median: 0.702 ms
- Speedup: 180.91x
- Cache acceptance checks: 8/8 passed

Owner isolation, TTL expiration and key separation verified.
Original owner-wide benchmark intentionally blocked by corpus scope guard.
Live MCP end-to-end cache latency remains unmeasured.

## Advanced RAG retrieval

- Corpus: 2 chunks
- Cases: 5
- Repetitions: 3
- Total observations: 45

| Profile | Median ms | P95 ms | Recall | Returned precision |
|---|---:|---:|---:|---:|
| Standard | 59.66 | 109.76 | 1.00 | 0.50 |
| Advanced | 71.87 | 409.88 | 1.00 | 0.75 |
| Deep | 74.02 | 471.69 | 1.00 | 0.75 |

All profiles returned evidence for the unanswerable case.
Advanced and Deep correctly identified insufficient lexical evidence.
Final generated-answer abstention was not measured in this benchmark.

## API profiling

- Internal authenticated read median: 2.092 ms
- Internal authenticated read P95: 2.414 ms
- Browser HTTP 200 and streaming: operator verified
- Authenticated first-token latency: not measured

## Generation worker

Controlled synthetic Word generation:

- Provider: Ollama
- Queue wait: 955.264 ms
- Execution: 81505.225 ms
- Total: 82460.489 ms
- Acceptance checks: 10/10 passed

Existing generation API view and live worker verified.
Job ownership and generated artifact ownership matched.
Internal synthetic identity used instead of Keycloak login.

## Direct Ollama streaming

- Model: llama3.2
- Initial first-token latency: 6481.440 ms
- Warm first-token sample 1: 102.981 ms
- Warm first-token sample 2: 49.277 ms
- Initial model loading: 5926.322 ms

## Resource monitoring

- Host usable RAM: approximately 7.37 GiB
- Minimum sampled available RAM: 303.4 MiB
- Maximum sampled GPU memory: 2707 MiB
- GPU memory capacity: 4096 MiB
- Resource samples: 7
- Sampling duration: approximately 33 seconds

Resource samples are not synchronized with the later controlled worker test.
Short utilization peaks may not have been captured.

## Regression

- Backend test executions: 1214
- Frontend test executions: 148
- Total test executions: 1362
- All executed suites passed
- Django system check: passed
- Migration consistency: passed
- Frontend production build: passed

Some test modules overlap; execution count is not a unique test count.

## Security and limitations

- Existing owner-wide corpus guard retained.
- No private document retrieval in synthetic cache and worker smoke tests.
- No public authentication bypass introduced.
- Worker benchmark used an internal synthetic identity.
- Synthetic benchmark artifacts remain in local storage.
- Raw benchmark reports remain outside the repository.
- Benchmark results do not establish production-scale capacity.
- Live MCP latency and authenticated first-token latency remain unmeasured.

## Next batch

Phase 13.2-13.3: Redis infrastructure and shared caching.

Preserve SQLite fallback, owner isolation, bounded cache capacity,
TTL behavior and local Ollama compatibility.

Use conservative memory limits for the low-memory development machine.
Compare equivalent workloads against this baseline.
