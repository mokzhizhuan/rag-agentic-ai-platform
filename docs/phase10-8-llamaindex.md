\# Phase 10.8 — LlamaIndex Integration



\## 1. Objective



Extend the RAG Agentic AI Platform with LlamaIndex while preserving the existing Custom Python, LangChain and LangGraph pipelines.



The integration follows a local-first architecture using Ollama, PostgreSQL with pgvector, Django REST Framework, React, Keycloak and Docker Compose.



\## 2. Dependencies



| Package | Version |

|---|---|

| llama-index-core | 0.14.26 |

| llama-index-llms-ollama | 0.12.0 |

| llama-index-embeddings-ollama | 0.11.0 |

| RAGAS | 0.4.4 |



\## 3. LlamaIndex implementation



\- SentenceSplitter for token-aware document segmentation.

\- TextNode for representing retrieved text and associated metadata.

\- NodeWithScore for representing retrieved nodes and similarity scores.

\- Custom BaseRetriever backed by Django ORM and pgvector.

\- Local query embedding through OllamaEmbedding.

\- Streaming answer generation through the LlamaIndex Ollama integration.

\- Shared generation prompts and conversation context.

\- Framework selection in the React AI Chat interface.



The existing PostgreSQL knowledge store remains the source of indexed document content. A separate LlamaIndex vector database is not required.



\## 4. Document ingestion



Supported ingestion frameworks:



\- Custom Python

\- LangChain

\- LlamaIndex



LlamaIndex default splitter configuration:



\- Chunk size: 192 tokens.

\- Chunk overlap: 32 tokens.



Document embeddings are generated through the shared embedding service.



\## 5. Retrieval and security



Retrieval is restricted to documents owned by the authenticated user.



Additional retrieval constraints include document readiness, embedding provider, embedding model, similarity threshold and Top K.



Keycloak remains responsible for authentication. Django validates access tokens and enforces API authorization.



\## 6. Four-framework benchmarking



All four generation frameworks can be evaluated using the same question and authorized document collection.



A recorded NodeWithScore benchmark produced the following results:



| Framework | Total latency | Retrieved chunks |

|---|---:|---:|

| Custom Python | 1982.58 ms | 2 |

| LangChain | 2433.66 ms | 2 |

| LangGraph | 1399.34 ms | 2 |

| LlamaIndex | 849.13 ms | 2 |



All frameworks retrieved matching evidence and generated factually correct answers.



LlamaIndex executed last and produced a shorter answer. These single-run timings do not establish general framework superiority.



\## 7. Observability



LlamaIndex execution metadata is supported by the existing local observability system.



LangSmith and Langfuse use the shared privacy sanitizer and manual metadata-only export architecture.



Automatic cloud tracing remains disabled.



Local recording and mocked cloud export compatibility tests passed. Actual LlamaIndex cloud delivery was not required for this milestone.



\## 8. RAGAS evaluation



The full evaluation uses:



\- 10 evaluation questions.

\- Four AI frameworks.

\- Two generation prompt profiles.

\- 80 captured responses.

\- Five semantic metrics per response.

\- 400 semantic metric records.



\### Configuration



| Setting | Value |

|---|---|

| Generation provider | Ollama |

| Generation model | llama3.2 |

| Evaluation judge | qwen2.5:3b |

| Embedding model | nomic-embed-text |

| Retrieval Top K | 1 |

| Minimum similarity | 0.15 |

| Answer relevancy strictness | 3 |

| Structural retry | Disabled |

| Prompt profiles | original-v1, grounded-v2 |

| Faithfulness and correctness profile | local-unified-id-v2 |

| Other semantic metrics | ragas-native-v1 |



\### Evaluation outcomes



| Metric | Original V1 | Grounded V2 |

|---|---:|---:|

| Faithfulness | 0.9762 | 0.8657 |

| Factual correctness | 0.5617 | 0.6558 |

| Answer relevancy | 0.7150 | 0.9307 |

| Context precision | 1.0000 | 1.0000 |

| Context recall | 0.8889 | 0.8889 |



Undefined and not-applicable scores are excluded from numerical averages.



The experiment contains 40 matched prompt pairs. Faithfulness has 28 valid numerical pairs because eight V1 scores are undefined.



\### Metric status distribution



| Status | Records |

|---|---:|

| Successful numerical scores | 352 |

| Undefined | 8 |

| Not applicable | 40 |

| Failed | 0 |

| Total | 400 |



\### Application quality



\- Answer attempts: 64.

\- Citation presence: 1 of 64 applicable answers.

\- Classification coverage: 93.75%.

\- Abstention decision accuracy among classified responses: 93.33%.

\- Automatically detected false refusals: five in V1 and zero in V2.

\- Mean pipeline latency: approximately 1.25 seconds.



Grounded V2 improved measured answer relevancy and reduced unnecessary refusals. It remains an experimental prompt profile rather than an automatically deployed production replacement.



\## 9. Evaluation persistence



The full experiment was successfully imported into PostgreSQL using the evaluation-bundle-v1 format.



Verified safeguards:



\- Schema validation.

\- Owner confirmation.

\- Dry-run import.

\- Transactional persistence.

\- Duplicate bundle detection.

\- Preservation of historical evaluation records.

\- Read-only authenticated evaluation API.



The aggregator supports quality records with an absent status field while continuing to reject explicit non-success statuses.



\## 10. Reproducibility



The evaluation corpus contained four ready documents and 40 indexed chunks.



Corpus SHA-256:



`a594e00d10908f2e6e89d9ca52ec2b1f8538a1c7c58c83c8744ae0e141f42da0`



Canonical evaluation bundle SHA-256:



`9478ab1c81f885723c7e59e56a8e1f5cbf404e774c97abd5c96eb401704b6ba2`



The corpus fingerprint was unchanged before and after evaluation.



\## 11. Validation



The recorded final integration regression passed 98 automated tests.



Additional validation:



\- Backend and generation-worker dependency checks passed.

\- Django system checks reported no issues.

\- All database migrations were applied.

\- TypeScript compilation passed.

\- Vite production build passed.

\- All five Docker Compose services were running.

\- Unauthenticated evaluation requests returned HTTP 401.

\- The React evaluation dashboard displayed the imported experiment.



\## 12. Known limitations



\- Inline citation coverage remains low.

\- The Django JWT evaluation question exposed a shared retrieval regression.

\- Local evaluation judges can produce incorrect semantic verdicts.

\- Context precision does not independently establish complete evidence coverage.

\- Model warm-up and execution order affect benchmark latency.

\- Auto routing requires additional intent-classification improvements.

\- General generation may be truncated by output-token limits.

\- LlamaIndex generation and retrieval currently use local Ollama.

\- Additional end-to-end streaming and multi-chunk ingestion tests remain useful.



Historical Phase 10.7 evaluation results are preserved. The expanded Phase 10.8 corpus and dataset prevent a strictly controlled historical before-and-after comparison.



\## 13. Next phase



Phase 10.9 — Langflow visual AI orchestration.



The existing four-framework RAG architecture will be retained while investigating local visual workflow development and integration.

