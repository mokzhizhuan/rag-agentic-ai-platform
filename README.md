# RAG Workspace and Cedar Workspace

One application built with React, TypeScript, Django REST Framework, Keycloak, PostgreSQL/pgvector, Docker Compose and Ollama.

| Edition | Deployment |
| --- | --- |
| RAG Workspace, one computer | `docker compose up -d --build` or the local startup runner. |
| RAG Workspace, private network | Self-hosted for several people with `compose.self-hosted.yml` and no cloud service. See the [network guide](docs/operations/SELF-HOSTED-NETWORK.md). |
| Cedar Workspace | Cloud staging on a Linux VM. See the [deployment guide](docs/operations/CLOUD-DEPLOYMENT.md). |

## Features

- Owner-isolated document ingestion, chunking, embeddings, cosine retrieval and cited chat. Custom Python, LangChain, LangGraph, LlamaIndex and Langflow RAG routes; not every engine supports every mode/provider.
- Chat history, temporary/saved attachments and optional personal memory for supported chat routes; Langflow uses a separate temporary RAG session.
- LangGraph legacy read-only routing and persistence; experimental bounded Advanced Agent streaming; independent durable single/multi-agent jobs backed by PostgreSQL and a dedicated worker.
- Allowlisted calculator and knowledge-search tools; native or local stdio MCP transport; manual per-operation approval, cancellation, idempotency and checkpoint recovery. Structured multi-field RAG with bounded refinement and abstention.
- Private generated artifacts, character anchors and a separate generation worker. Model/provider capability depends on configuration; not a guarantee of image/video generation.
- Five-framework benchmark comparison, historical RAGAS/integrated evaluation, deterministic seven-case agent fixture evaluation, local observability and diagnostics.

## Architecture

```mermaid
flowchart TD
  UI[React SPA] -->|Authorization Code + PKCE| KC[Keycloak]
  UI -->|Bearer token / SSE / JSON| API[Django REST API]
  API -->|JWKS validation| KC
  API --> PG[(PostgreSQL + pgvector)]
  KC --> KDB[(Keycloak database)]
  API --> RAG[Custom / LangChain / LangGraph / LlamaIndex]
  API --> LF[Langflow controlled workflow]
  RAG --> PG
  RAG --> Ollama[Host Ollama]
  LF --> Ollama
  API --> Queue[(Durable runs and artifact jobs)]
  Queue --> AW[Agent worker]
  Queue --> GW[Generation worker]
  AW --> Tools[Closed tools: native or stdio MCP]
  Tools --> PG
  Tools --> Ollama
  AW --> PG
  GW --> Media[Private media]
  GW --> PG
```

The normal Phase 13 optimized Compose services are `db`, `keycloak`, `backend`, `frontend`, `celery-worker`, `redis-cache`, `redis-broker`, and `langflow`. The legacy `generation-worker` and `agent-worker` require the explicit `phase13-legacy` profile and polling mode. Ollama runs on the host. PostgreSQL holds separate `ragdb` and `keycloak` databases; Langflow has its own named volume. See [Architecture and API](docs/ARCHITECTURE-AND-API.md).

## Start a new development environment (Windows PowerShell)

Install Git, Docker Desktop and Ollama. On Windows use PowerShell 5.1 release scripts with Docker Python 3.10+; no host Python installation is required. Ports 5174, 8200, 8180 and 7860 must be available. For an existing environment **do not overwrite .env, secrets, workflows, or volumes**. Follow the recovery guide instead when transferring existing data.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
New-Item -ItemType Directory -Path secrets -Force | Out-Null
foreach ($name in @('openai_api_key.txt','langsmith_api_key.txt','langfuse_public_key.txt','langfuse_secret_key.txt','langflow_api_key.txt')) { if (-not (Test-Path "secrets/$name")) { New-Item -ItemType File -Path "secrets/$name" | Out-Null } }
```

Set strong local passwords and a random Django secret in `.env`, including the required Langflow administrator password. Set secret files only for providers you actually use (empty placeholder files satisfy the Compose mounts but do not configure a provider). Never commit these values. For existing PostgreSQL volumes, changing `.env` does not rotate database credentials. Install matching local models for a new empty knowledge base:

```powershell
ollama pull llama3.2
ollama pull granite-embedding:278m
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode SelfTest
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode Persist
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode Start
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode Status
```

Upgrading from `nomic-embed-text`, or adding hosted providers? See [Models and providers](docs/MODEL-PROVIDERS.md).

See [local runtime setup](docs/operations/RUNTIME-SECURITY.md) before persisting settings or restarting an existing system. The startup runner may need to build/pull missing images for a new installation. The dependency installation/model downloads need network access and disk space. On your existing environment, reuse the working images/model tags instead of rebuilding unnecessarily. Verify the backend migration finishes before using the workers.

| Interface | Local address |
|---|---|
| Application | http://localhost:5174/ |
| Django health | http://localhost:8200/api/health/ |
| Keycloak admin | http://localhost:8180/admin/ |
| Langflow | http://localhost:7860/ |

Create an application user in realm `rag-app` via Keycloak, set a non-temporary password and assign the `rag-user` realm role for the intended local setup. Use the application user, not the bootstrap admin. JWT signature, expiry, issuer, audience and identity claims are checked by Django; authenticated subject and resource ownership are the primary application authorization boundary. Realm import happens on first creation, not on every restart.

For Langflow, follow [the workflow setup](langflow/README.md). Use the configured workflow IDs and backend-mounted API key; enable RAG/benchmark flags only after reviewing the controlled workflow and privacy settings. For local agents, retain Ollama embeddings and the existing embedding model; changing the model does not migrate existing vectors. Optional cloud providers may cost money and receive content; they are not needed for local acceptance.

## Verify and release

```powershell
docker compose exec -T backend python manage.py check
docker compose exec -T backend python manage.py system_integration_check
docker compose --profile phase13-tasks exec -T celery-worker python -m ai_frameworks.langgraph_agent.mcp_local.diagnostics
```

See [release guide](docs/release.md) for the selected regression runner, final browser checks, safe backups, isolated logical restore and release gate. [Part 2 roadmap](docs/PART-2-ROADMAP.md), [Part 1 completion](docs/PART-1-COMPLETION.md), and [Cross-laptop recovery](docs/CROSS-LAPTOP-RECOVERY.md) preserve the historical development context.

## Security and limits

Keep the development stack on loopback. Django DEBUG, Keycloak start-dev, HTTP, local service credentials, local stdio MCP and the Vite development server are **not production hardening**. Do not expose the stack or publish local images/archives with private data. Current agents restrict tool capabilities but cannot guarantee semantic correctness or catch arbitrary secret strings. Agent fixture 7/7 is a finite synthetic acceptance result, not universal answer accuracy. Model invocation, tool budgets, approvals and cancellations have distinct limitations; see the release guide and phase-specific docs. No commercial cloud API is required for the local release checks.

### Local release acceptance

See [CI and release acceptance](docs/operations/FINAL-ACCEPTANCE.md) for the hosted synthetic regression and exact-commit local release gate. Private configuration, evaluation fixtures and backup payloads remain local.
