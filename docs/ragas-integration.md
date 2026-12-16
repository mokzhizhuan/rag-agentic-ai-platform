\# Phase 10.7 — Local RAGAS Evaluation



\## Overview



Phase 10.7 introduces a local RAG evaluation system for comparing retrieval quality, generated answer quality, citation behaviour, abstention decisions and pipeline performance.



The implementation supports three execution frameworks:



\- Custom Python

\- LangChain

\- LangGraph



Evaluation uses local Ollama models without requiring paid AI inference APIs.



\## Architecture



```mermaid

flowchart TD

&#x20;   A\[Benchmark Dataset] --> B\[Response Capture]

&#x20;   B --> C\[Custom Python]

&#x20;   B --> D\[LangChain]

&#x20;   B --> E\[LangGraph]

&#x20;   C --> F\[Captured Responses and Context]

&#x20;   D --> F

&#x20;   E --> F

&#x20;   F --> G\[RAGAS Semantic Evaluation]

&#x20;   F --> H\[Application Quality Evaluation]

&#x20;   G --> I\[Result Aggregator]

&#x20;   H --> I

&#x20;   I --> J\[Validated JSON Bundle]

&#x20;   J --> K\[PostgreSQL]

&#x20;   K --> L\[Keycloak-Protected Django REST API]

&#x20;   L --> M\[React AI Evaluation Dashboard]

```



\## Evaluation Metrics



| Metric | Purpose |

|---|---|

| Context precision | Measures retrieval relevance and ranking |

| Context recall | Measures evidence completeness |

| Faithfulness | Measures whether answer claims are supported by context |

| Factual correctness | Compares generated answers against reference answers |

| Answer relevancy | Measures relevance to the original question |

| Citation presence | Detects inline source citations |

| Citation index validity | Validates references to retrieved sources |

| False refusal rate | Measures incorrect refusals |

| Correct abstention rate | Measures appropriate refusals |

| Pipeline latency | Measures application execution performance |



\## Benchmark Configuration



\- Generation model: llama3.2

\- Evaluation judge: qwen2.5:3b

\- Embedding model: nomic-embed-text

\- Retrieval Top K: 1

\- Minimum similarity: 0.15

\- Answer relevancy strictness: 3

\- Structural retry: disabled

\- Prompt profiles: original-v1 and grounded-v2

\- Faithfulness and factual correctness profile: local-unified-id-v2 (experimental)

\- Remaining semantic metric profile: ragas-native-v1



\## Full Benchmark Results



The benchmark contains nine questions, three frameworks and two generation prompt profiles.



| Measurement | Result |

|---|---:|

| Captured responses | 54 |

| Matched prompt pairs | 27 |

| Semantic metric records | 270 |

| Successful numerical results | 234 |

| Undefined results | 6 |

| Not-applicable results | 30 |

| Evaluation execution failures | 0 |

| Application quality records | 54 |



\### Prompt Comparison



| Metric | Original V1 | Grounded V2 |

|---|---:|---:|

| Context precision | 1.0000 | 1.0000 |

| Context recall | 1.0000 | 1.0000 |

| Faithfulness | 0.8333 | 0.8125 |

| Factual correctness | 0.4850 | 0.7333 |

| Answer relevancy | 0.6820 | 0.9214 |



Faithfulness averages have different eligible sample counts. The dashboard also supports matched-pair comparisons to avoid comparing incompatible observations.



Grounded V2 improved measured factual correctness and answer relevancy across all three frameworks.



\## Application Quality



| Metric | Result |

|---|---:|

| Citation presence | 7/42 — 16.7% |

| Citation index validity | 7/7 — 100% |

| False refusal rate | 4/46 — 8.7% |

| Correct abstention rate | 3/3 — 100% |

| Abstention decision accuracy | 45/49 — 91.8% |

| Classification coverage | 49/54 — 90.7% |

| Manual review required | 5/54 |

| Mean pipeline latency | 1.38 seconds |



Abstention accuracy excludes unclassified responses. Citation index validity does not establish factual support.



\## Database Architecture



The evaluation application introduces three models:



\- EvaluationRun: experiment configuration, ownership and bundle fingerprint.

\- EvaluationResponse: response-level metadata, quality measurements and retrieval configuration.

\- EvaluationMetricResult: semantic scores, execution status and evaluator configuration.



Imports support dry-run validation, transaction rollback and duplicate detection using owner-scoped bundle fingerprints.



\## REST API



| Method | Endpoint | Purpose |

|---|---|---|

| GET | /api/evaluation/ | List owned evaluation experiments |

| GET | /api/evaluation/{id}/ | Retrieve an owned evaluation experiment |



Endpoints require authentication and enforce owner isolation.



Imported experiments are read-only through the API. Raw retrieved passages and generated answer text are excluded from the evaluation API.



\## Frontend Features



\- Experiment selection and refresh

\- Summary metric cards

\- Framework comparison charts

\- Prompt profile filtering

\- Benchmark case filtering

\- Metric status filtering

\- Application quality statistics

\- Original V1 versus Grounded V2 paired comparison

\- Individual response inspection

\- Evaluation configuration inspection

\- Empty-result handling



Undefined and not-applicable scores are preserved rather than converted into zero.



\## Validation



Final regression testing completed on 2 December 2026.



\- Evaluation API tests: 10 passed

\- Evaluation import tests: 12 passed

\- Observability regression tests: 8 passed

\- Django system checks: passed

\- Database migration consistency: passed

\- Python dependency consistency: passed

\- TypeScript compilation: passed

\- Vite production build: passed

\- Live unauthenticated API requests: HTTP 401

\- Duplicate import protection: verified

\- Full benchmark dashboard and paired comparison: verified



Authenticated dashboard loading was demonstrated. Explicit authenticated HTTP status capture remains a separate verification item.



\## Known Limitations



1\. The local evaluation judge can return structurally valid but semantically incorrect assessments.

2\. The benchmark is small and uses a single retrieved passage per response.

3\. Citation presence remains low despite improved answer relevance.

4\. Extended refusal explanations may require manual classification.

5\. Model warm-up and response length affect latency comparisons.

6\. Historical benchmark ownership is operator-confirmed.

7\. Results are descriptive and do not establish general framework superiority.



The current results are retained as a baseline for future experiments.



\## Future Development



\- Larger and more diverse evaluation datasets

\- Improved citation generation and claim verification

\- Improved abstention classification

\- Controlled repeated latency benchmarks

\- Capture-time ownership provenance

\- LlamaIndex integration

\- Langflow integration



