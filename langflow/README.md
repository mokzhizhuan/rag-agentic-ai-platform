\# Langflow Integration — Phase 10.9.5



\## Overview



This directory contains the exported workflows required by the RAG Agentic AI Platform.



The integration uses Django, Keycloak, PostgreSQL, pgvector, Langflow and locally hosted Ollama models.



\## Workflow files



| File | Purpose |

|---|---|

| workflows/ollama-basic-chat.json | Basic Ollama question-and-answer workflow |

| workflows/ollama-rag.json | Secure owner-isolated RAG generation workflow |



\## Requirements



\- Docker Desktop

\- Langflow 1.13.5

\- Ollama

\- llama3.2:latest

\- granite-embedding:278m



\## Restore on another computer



1\. Clone the repository and select the phase10-9-langflow branch.

2\. Create a local .env file using .env.example as a reference.

3\. Configure local credentials and Docker secret files.

4\. Install Ollama and download the required models.

5\. Start the Docker Compose services.

6\. Open Langflow at http://localhost:7860.

7\. Import both workflow JSON files.

8\. Verify the Ollama connection URL is http://host.docker.internal:11434.

9\. Obtain the actual workflow IDs from Langflow.

10\. Configure LANGFLOW\_FLOW\_ID and LANGFLOW\_RAG\_FLOW\_ID in the local .env file.

11\. Generate a new Langflow API key.

12\. Save the API key in secrets/langflow\_api\_key.txt.

13\. Recreate the backend container to apply the environment configuration.

14\. Verify the Django system configuration and execute the regression tests.



Keep LANGFLOW\_RAG\_API\_ENABLED=false until the frontend integration is ready.



\## Security architecture



\- Keycloak JWT authentication.

\- Django-controlled owner authorization.

\- Owner-filtered PostgreSQL and pgvector retrieval.

\- Restricted context delivery to Langflow.

\- Separate basic and RAG workflows.

\- Unique Langflow execution sessions.

\- Citation index validation.

\- Local Ollama generation.

\- Disabled RAG workflow message storage.

\- Disabled Langflow tracing and execution-content storage through the configured runtime privacy settings.



The Langflow workflow does not directly access the application knowledge database. Django retrieves authorized passages and supplies the required context.



\## Verification results



Phase 10.9.5 achieved:



\- 210 passing automated regression tests.

\- 12/12 live RAG orchestration checks.

\- 40/40 live authenticated API checks.

\- 12/12 benchmark answers correct.

\- 12/12 benchmark document isolation checks passed.

\- 12/12 benchmark citation index checks passed.



\## Performance baseline



Local benchmark using llama3.2 on NVIDIA GTX 1650:



| Metric | Result |

|---|---:|

| First request with initially unloaded models | 13.702 seconds |

| Mean response excluding first request | 1.222 seconds |

| Mean retrieval excluding first request | 59.95 milliseconds |

| Mean generation excluding first request | 1,158.26 milliseconds |

| Fastest response | 1.057 seconds |



\## Limitations



The benchmark uses sequential requests and small synthetic documents. Concurrent-user performance and large-document performance require additional evaluation.



Citation index validation does not guarantee semantic citation accuracy.



The privacy audit verified the absence of a synthetic marker in the inspected runtime storage and logs. It is not a universal zero-retention guarantee.



GitHub preserves the source code and exported workflows, but does not preserve local database contents, Docker volumes, Keycloak users or actual API credentials.



Workflow restoration on another computer must be verified after import.



\## Development roadmap



\- Phase 10.9.5: Secure Langflow RAG backend.

\- Phase 10.9.6: React Langflow integration.

\- Phase 10.9.7: Five-framework RAG benchmarking.

\- Phase 10.9.8: Observability and RAGAS evaluation.

