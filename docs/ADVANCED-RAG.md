# Phase 12 — Advanced RAG (local development)

## Architecture

The existing Django REST, Keycloak, React, PostgreSQL/pgvector and Ollama stack remains intact. Standard retrieval is the existing path. Advanced retrieval is opt-in: owner-scoped semantic and PostgreSQL keyword candidates, reciprocal rank fusion, deterministic lexical reranking, adaptive passage selection and extractive compression. Deep adds bounded deterministic query rewriting/decomposition and sequential multi-query retrieval. Scores from different stages are not directly comparable. No new service or paid API is required.

The Retrieval Lab compares the three profiles on the same authorized corpus, with optional selected-document scope and metadata filters. It performs retrieval only; manual relevance labels and literal citation checks are not semantic evaluation. CSV and XLSX are indexed as rows with location metadata; PDF/DOCX also support structured location metadata. Custom Python supports standard, semantic and hierarchical chunking; migration `knowledge.0005_advanced_chunking` preserves standard as the default. Existing documents need not be reindexed. Hierarchical children retain parent metadata, not automatic parent expansion.

Grounded Chat is opt-in in Standard RAG mode with local Ollama and Custom Python, LangChain or LlamaIndex generation. Shared retrieval is owner-wide, standalone and without attachments. The system checks bounded lexical content-term coverage, buffers generation, validates literal citation support and only publishes accepted output. If validation rejects generated text, the fallback can publish labeled excerpts from the highest ranked registry entry; otherwise it abstains. Standard Chat, Agentic and other existing routes remain unchanged.

## Acceptance evidence (8 December 2026)

Operator-provided logs: Phase 12.14 targeted backend 175 tests; correction suite 25 tests (overlapping); consolidated runner reported success after restoring the approved private historical fixture. Expected consolidated counts from established suite sizes: 1,214 backend + 148 frontend = 1,362 executions, including overlapping suites, not unique test cases. The final uploaded log starts midway through backend execution; historical evaluation 197/197 and all 148 frontend tests are directly visible, with Django check, migration check and Vite build passing. These are pre-12.15 housekeeping results; rerun after changes.

Live acceptance: nine reported framework/profile combinations, Atlas authentication and database excerpts, missing hosting region abstention, LangGraph calculator 300 and knowledge-search Keycloak. CSV/XLSX each indexed four rows; row 4 returned CEDAR-1214-TEST (Excel worksheet Infrastructure). Semantic TXT indexed 29 chunks; hierarchical TXT five. Selected-document retrieval preserved the identifier in all profiles. Semantic context 470 -> 147 characters; hierarchical 1959 -> 443, primarily adaptive selection. Tests used synthetic fixtures and narrow scopes, not production evaluation.

Atlas quality dataset: five questions, three repeats, three profiles (45 observations). Answerable ranking metrics use 12 observations/profile; unanswerable empty-evidence metric uses three. Results:

| Metric | Standard | Advanced | Deep |
|---|---:|---:|---:|
| Precision@8 | .125 | .125 | .125 |
| Recall@8 / MRR / nDCG@8 | 1 | 1 | 1 |
| Returned precision | .50 | .75 | .75 |
| Keyword hit rate | N/A | 1 | 1 |
| Lexical sufficiency accuracy | N/A | 15/15 | 15/15 |
| Empty evidence accuracy | 0/3 | 0/3 | 0/3 |
| Mean latency (ms) | 61.22 | 79.49 | 101.31 |
| P95 (ms) | 190.28 | 286.24 | 516.91 |
| Context reduction | 0% | 6.27% | 6.27% |

The lexical gate correctly classified this small dataset despite nonempty retrieval for unanswerable questions. No generation or semantic correctness is established by this benchmark. Single-run timings and small samples are descriptive only. Idle Docker snapshot: seven services running, DB healthy, approximately 1.98 GiB summed reported container memory, no loaded Ollama model; not peak or host memory.

## Reproduction and privacy

Run from repository root in PowerShell with services running, no active jobs or ingestion, and no existing test_ragdb database:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/retrieval/regression.ps1 -HistoricalBundle "$env:USERPROFILE\Downloads\RAG-Platform-Backups\private-evaluation-fixtures\phase10-9-7E-8I-integrated-bundle-v2.json"
```

Without the argument the runner checks the existing container fixture, then the default private backup path if absent. The approved canonical fingerprint must match before tests start; invalid existing fixtures fail closed (supply the explicit approved path to replace). `-Phase12Only` does not need the historical fixture and is not the full regression. The fixture remains outside Git; do not commit it, raw evaluation reports, credentials, runtime media or backups. Container recreation can remove `/tmp` files. The full runner is a local development check, not the Part 2 release gate or deployment certification.

Generate fresh synthetic ingestion fixtures in a new directory using `python /app/knowledge/benchmark_examples/make_ingestion_fixtures.py <new-directory>` inside the backend. TXT fixtures now have distinct strategy prefixes. Upload one at a time and select the intended strategy before indexing. Clear metadata filters between tests. Keep benchmark reports in private local storage.

## Known limitations / deferred work

Lexical coverage and literal citations are not entailment, contradiction detection or semantic factual verification. Fallback is restricted to one highest-ranked registry entry; separated chunks or cross-document answers can abstain. Generated natural answers were not consistently verified in live tests. Semantic chunking can over-segment. Parent expansion, model-based reranking, broader evaluation corpora, robust query planning, multi-source fallback, and production load testing are future work. Advanced/Deep Chat does not support OpenAI, LangGraph, Langflow, attachments or agent modes. Grounding INFO logs were not observed in the operator's filtered output. Deployment and infrastructure hardening deferred until after Phase 16. No production readiness claim.
