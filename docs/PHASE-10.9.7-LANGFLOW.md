# Phase 10.9.7 — Five-framework RAG integration and acceptance

Acceptance record: 7 December 2026. Tested source checkpoint: `8f11a8c36e5225688cfc385570415216add44ff0`, branch `phase10-9-langflow`.

## Overview

This local-development application provides authenticated retrieval-augmented generation (RAG), framework comparison, evaluation and observability. React calls Django REST APIs; Keycloak issues access tokens; PostgreSQL with pgvector stores document chunks and embeddings. Ollama provides local generation and embeddings. Docker Compose coordinates the application services.

## Framework integration

| Engine | Benchmark role |
| --- | --- |
| Custom Python | Direct application retrieval and generation baseline |
| LangChain | Framework-based RAG |
| LangGraph | Stateful graph execution, including routing, retrieval and generation |
| LlamaIndex | Framework-native retrieval and generation integration |
| Langflow | Explicit opt-in, non-streaming workflow benchmark |

The default benchmark selection remains the original four engines. Langflow requires its integration and benchmark feature flags. Its benchmark adapter uses authorized retrieval and bounded supplied context. Its configured model label is not runtime model attestation. First-token measurements for non-streaming Langflow are unavailable, not zero.

## Architecture and security

```mermaid
flowchart LR
    U[React browser] -->|Login| K[Keycloak]
    K -->|Access token| U
    U -->|Bearer JWT| D[Django REST API]
    D -->|JWKS signature verification| K
    D -->|Owner-filtered retrieval| P[(PostgreSQL / pgvector)]
    P --> D
    D --> E[Selected RAG engine]
    E --> O[Local Ollama]
    E -->|Langflow adapter| L[Langflow workflow]
    L --> O
    S[Backend Docker secret files] --> D
```

The authentication implementation restricts JWT signing to RS256 and validates signature, issuer, audience, expiry and identity claims. The benchmark API rejects unexpected request fields, non-object JSON bodies and invalid authenticated subjects. The authenticated subject, rather than a client-provided owner identifier, determines retrieval ownership. Invalid JWT logs report exception types without decoding unverified claims for diagnostic output.

Backend API credentials are loaded from Docker secret files. The selected frontend environment variables and secret paths were absent in runtime inspections. A pattern scan of four frontend build files found no potential credential matches. Git filename and ignore-rule checks found no matching live secret files tracked; `.env.example` remains a template. These checks are limited in scope and are not a comprehensive audit of repository history, workflow retention or every possible credential exposure path.

## Benchmark methodology and observations

Benchmarks execute selected engines sequentially against the same question and authorized collection. Default, reverse and randomized ordering are supported. Warm-up, caching, output length and workflow overhead affect observed latency. Retrieved and supplied passage counts are distinct; citation index validity is not proof of semantic support.

A repeated local workload produced these mean latencies across rounds 2–4 (three observations per engine, first round excluded):

| Engine | Mean latency (ms) |
| --- | ---: |
| Custom Python | 382.18 |
| LangChain | 448.92 |
| LangGraph | 458.52 |
| LlamaIndex | 439.03 |
| Langflow | 621.82 |

These are workload-specific observations, not general framework speed rankings. The broader live acceptance covered 55 internal framework executions, including 30 synthetic cross-owner observations, with no unauthorized returned sources observed. Two browser comparisons produced ten correct owner-specific answers. The browser acceptance checklist was manually confirmed by the operator; individual network and source screenshots were not independently reviewed.

## Evaluation methodology

The controlled experiment uses ten questions across five frameworks, yielding 50 frozen responses and 250 metric records. The evaluation includes context precision, context recall, faithfulness, factual correctness and answer relevancy. Retrieval scope, embedding configuration, prompt profile, model and dataset identity are retained to prevent incompatible results from being pooled.

The experimental integrated evaluator uses reviewed reference claims for context recall, hybrid answer claim extraction, individual claim verification with bounded structural retries, and bidirectional factual correctness. Context precision and answer relevancy retain native RAGAS metric profiles. The local judge is Qwen2.5:3B; the embedding model is nomic-embed-text. Valid numeric zero is preserved; undefined, failed and not-applicable outcomes are distinguished. Provisional scores and review-required results remain visible rather than silently repaired.

| Integrated evaluation metric | Mean of numeric scores (rounded) |
| --- | ---: |
| Context precision | 1.0000 |
| Context recall | 1.0000 |
| Faithfulness | 0.8889 |
| Factual correctness | 0.8121 |
| Answer relevancy | 0.7538 |

The updated metric protocols evaluate the same frozen responses as the baseline. Changes in evaluation scores are not evidence that generated answers improved. The means include provisional numeric scores and have different numeric denominators. The small local judge has known semantic and extraction limitations; the integrated evaluator remains experimental.

Integrated Run 8 contains 221 successful numeric results, four undefined results, 25 not-applicable results, zero failed results, 12 provisional numeric scores and 13 review-required metrics.

## Final regression evidence

| Selected regression group | Passed |
| --- | ---: |
| Security and persistence | 99 |
| Benchmark and retrieval | 186 |
| Evaluation algorithms | 287 |
| Evaluation aggregation | 142 |
| Claim extraction | 72 |
| Application and observability | 64 |
| Dependency-sensitive regression | 86 |
| Frontend evaluation | 62 |
| **Total recorded automated regression executions** | **998** |

The backend subtotal is 936 and the frontend subtotal is 62. All selected groups reported success. Seven standalone synthetic retry scenarios and one local embedding compatibility diagnostic also passed; these are not included in the automated total. The embedding diagnostic confirmed 768-dimensional vectors and single/batch consistency for its sample inputs. These results do not claim exhaustive coverage of all repository diagnostics or production security.

The final Django system check reported no issues, migration consistency reported no changes, and the frontend production build passed. All six Compose services were running, with PostgreSQL healthy.

## Database integrity and reproducibility

Final database counts: eight evaluation runs, 258 response records and 1,290 metric records. The seven historical runs, 208 historical responses and 1,040 historical metrics matched their pre-import row fingerprints. Integrated Run 8 matched the approved artifact identity, provenance, selected response metadata for all 50 responses, and all 250 metric values and execution metadata.

The approved external artifact is `phase10-9-7E-8I-integrated-bundle-v2.json` (352,962 bytes). Its physical SHA-256 is `316913ccb6c273a35a301ad5ba2e0f01ce68c539ea4c97c34de89ddea400af7c`. Its canonical bundle SHA-256 is `87ba96efce6b807963e832664056d6f1ed5811559426b4c2948b7bc0dba2f185`. Keep approved artifacts in a secure backup separate from Git. Restore the file to the backend `/tmp/` directory when running artifact-dependent persistence tests; do not re-import merely to run regression tests.

## Local development and recovery

Use the repository's existing setup instructions and environment templates. Do not commit real `.env` files, API credentials, access tokens, private documents or raw evaluation captures. Git synchronization preserves code, not PostgreSQL volumes, uploaded documents, local models, Docker secrets or external evaluation artifacts. Back those up independently when moving between computers.

Local endpoints used during acceptance: frontend `http://localhost:5174`, backend `http://localhost:8200`, Keycloak `http://localhost:8180`, Langflow `http://localhost:7860`. Models used locally include llama3.2, qwen2.5:3b and nomic-embed-text.

Read-only environment checks:

```powershell
docker compose ps
docker compose exec -T backend python manage.py check
docker compose exec -T backend python manage.py makemigrations --check --dry-run
```

Avoid destructive volume removal when preserving existing data. This phase documents local acceptance, not cloud deployment or production readiness.

## Portfolio summary

Developed a local, authenticated multi-framework RAG application with owner-isolated vector retrieval, sequential framework benchmarking, versioned AI evaluation, observability, and backend credential protection. Validated the selected final regression groups with 998 successful automated test executions and eight separately recorded diagnostic scenarios. Evaluator research and benchmarking limitations are explicitly documented rather than presenting local measurements as universal performance or accuracy guarantees.
