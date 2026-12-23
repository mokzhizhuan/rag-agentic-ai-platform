# Cross-Laptop Recovery Guide

## Purpose

Restore the RAG Agentic AI Platform on another Windows
development computer without depending on a specific
drive letter.

## 1. Prerequisites

Install:

- Git
- Docker Desktop with WSL 2
- Ollama
- 7-Zip Manager
- Visual Studio Code (recommended)

Ensure Docker Desktop and Ollama are running.

## 2. Recover Source Code

Clone the recovery development branch into a new directory:

```powershell
git clone --branch phase10-10-backup-recovery https://github.com/mokzhizhuan/rag-agentic-ai-platform.git
cd rag-agentic-ai-platform
```

Do not overwrite an existing working repository.

Back up existing local media before pulling changes
into an older checkout.

## 3. Prepare Local Models

```powershell
ollama pull llama3.2
ollama pull qwen2.5:3b
ollama pull granite-embedding:278m
ollama list
```

Use compatible model versions when restoring existing
vector embeddings.

Do not change embedding models without evaluating
re-indexing requirements.

## 4. Recover Configuration and Secrets

Use 7-Zip Manager to open and test the encrypted
configuration and secrets archive.

Restore the following files:

- .env
- secrets/openai_api_key.txt
- secrets/langsmith_api_key.txt
- secrets/langfuse_public_key.txt
- secrets/langfuse_secret_key.txt
- secrets/langflow_api_key.txt

Preserve the original credentials when restoring an
existing database and Langflow environment.

Never commit these files or expose their contents.

For a fresh installation, use .env.example instead.

Replace placeholder passwords with secure local values.

## 5. Recover Private Media

Use 7-Zip Manager to test and extract the media archive.

Restore the directory structure under:

    backend/media/

Expected directories:

- knowledge
- artifacts_private
- character_anchors_private
- chat_private

Avoid overwriting newer files in an existing environment.

Private runtime media is excluded from Git tracking.

Historical Git commits may still contain older media.

## 6. Recover PostgreSQL

Open the verified recovery archive using 7-Zip Manager.

Identify the PostgreSQL dumps, manifests and recovery
scripts included in the archive.

Follow the corresponding PostgreSQL recovery procedure.

Restore to an isolated recovery target first.

Verify:

- PostgreSQL database integrity
- pgvector extension
- Application database tables
- Knowledge documents and chunks
- Vector embeddings
- Chat conversations and memory
- Benchmark and evaluation history
- Keycloak database data, where included

Do not overwrite existing database volumes until the
isolated recovery has passed.

## 7. Recover Langflow

Use the corresponding Langflow recovery manifest and
scripts included in the verified recovery archive.

Preserve:

- SQLite database
- Persistent configuration directory
- Workflow identities
- Encryption configuration
- Required credentials

Check SQLite database integrity before starting the
recovered Langflow service.

Verify:

- Administrator authentication
- API key authentication
- Basic Chat workflow
- RAG workflow
- Workflow IDs
- Credential decryption
- Ollama connectivity
- Owner-isolated retrieval

Offline archive verification does not guarantee
successful workflow execution after restoration.

## 8. Environment Readiness

Run from the repository directory:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\recovery\check-environment.ps1"
```

Resolve failed checks before application startup.

## 9. Application Acceptance

Use an isolated deployment with separate volumes,
container identities, media storage and non-conflicting
ports when another environment is already running.

Do not assume that changing the Compose project name
alone isolates all resources.

Verify the following after recovery:

### Infrastructure

- Django system check
- PostgreSQL and pgvector
- Keycloak authentication
- React frontend
- Generation worker
- Langflow connectivity

### AI Frameworks

- Custom Python
- LangChain
- LangGraph
- LlamaIndex
- Langflow

### Application Features

- Standard RAG
- Agentic workflows
- Knowledge Base retrieval
- Existing chat conversations
- Persistent AI memory
- Generated artifact downloads
- Chat attachments
- Benchmark history
- RAGAS evaluation history

### Security

- JWT authentication
- Unauthorized API rejection
- Owner-isolated data access
- Private media protection
- Docker Secrets configuration

### Observability

- LangSmith configuration
- Langfuse configuration
- Metadata-only tracing

Test external providers only when explicitly enabled.

## 10. Backup Storage Strategy

GitHub stores:

- Application source code
- Configuration templates
- Recovery documentation
- Recovery utility scripts

Encrypted local archives store:

- PostgreSQL backups
- Langflow backups
- Environment configuration
- API credentials
- Private runtime media

Use 7-Zip Manager for encrypted archive creation,
password verification and integrity testing.

Use PowerShell for environment checks, Git operations
and optional archive checksum verification.

Maintain separate verified backup copies.

Do not upload private recovery archives to GitHub.

## 11. Safety Requirements

Never run destructive cleanup commands against the
working environment during recovery.

Avoid:

- docker compose down -v
- docker volume prune
- git clean -fdx
- Unverified database overwrites

Keep recovery archives outside the repository.

Do not write additional backups to storage devices
with unresolved filesystem corruption.

External drive repair may be deferred until important
files have been backed up safely.

## 12. Tested Infrastructure Baseline

| Component | Version |
|---|---|
| PostgreSQL | 16 |
| pgvector | 0.8.7 |
| Keycloak | 26.8.1 |
| Langflow | 1.13.5 |
| Docker | 29.10.1 |
| Docker Compose | 5.8.1 |
| Ollama | 0.40.19 |
| Git | 2.56.1 |
| WSL | 3.0.5.0 |
| 7-Zip | 26.06 |

These versions describe the tested development
environment, not mandatory exact version requirements.

## 13. Recovery Acceptance Status

Completed:

- Source code synchronized with GitHub
- PostgreSQL backup checkpoint
- Langflow offline recovery checkpoint
- Combined recovery archive integrity verification
- Secondary recovery archive checksum verification
- Private media Git exclusion
- Portable environment template
- Docker Compose configuration validation
- Django system checks

Outstanding:

- Separate configuration archive confirmation
- Separate private media archive confirmation
- Isolated full application restoration
- Cross-laptop operational recovery
- Recovered Langflow workflow execution
- Recovered credential functionality

Archive integrity verification does not replace
a complete operational restoration test.
