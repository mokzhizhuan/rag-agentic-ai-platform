# RAG Workspace

Ask questions about your own documents and get answers that quote their sources. Everything can run on one computer or one small server with local models, for several people, in English, Chinese, Japanese and Korean.

Built with Python (Django REST Framework, Celery), React and TypeScript, PostgreSQL with pgvector, Redis, Keycloak and Ollama.

**Status:** ready for a local demo and for development. The setup for a private server is tested in containers, but never ran on a real public server. It is **not production-ready**; see the [release decision](docs/operations/RELEASE-DECISION.md).

## What it does

- **Standard chat** searches your documents and lets a local model write the answer, with its sources. This is the default.
- **Research** follows facts across documents and languages, shows disagreements, and answers with sentences copied from the sources. When the documents do not say, it refuses. You choose it per question.
- **Private by design:** every document, conversation, export and background job belongs to one person. Administrators cannot open them either.
- **Background work** survives a crashed worker, and a repeated request is never run or charged twice.
- **Measured, not claimed:** sealed question sets, gates fixed before each run, and the missed ones reported.

![A question in other words than the document, answered in Research with the quoted sentence and its source](docs/images/research-answer.png)

## How good are the answers?

Research on two sealed sets of 160 synthetic questions each, 40 per language, each version run once per set. Measured on 4 shared x86 processors and 16 GB, no graphics card. **The questions and labels were written by the same AI agent as the code. No person has reviewed the answers.**

| | Correct, of 256 answerable | Reworded, of 96 | Linked across documents, of 96 | Refused correctly, of 64 | Memory for models beside Standard | |
|---|---:|---:|---:|---:|---:|---|
| Research, shipped | 125 (49%) | 2 | 72 | 64 | 3.4 GB | On when you choose Research |
| Compact route | 175 (68%) | 41 | 76 | 63 | 3.4 GB | Experiment, off |
| Evidence route | 192 (75%) | 46 | 85 | 61 | 5.9 GB | Experiment, off |

The goal was 80% with 36 of 48 reworded questions per set. **Neither experiment reached it, so both stay off.** The trade-off: a second embedding model finds more, and needs 2.5 GB that a small server does not have. Methods, all sets and limits: [Measured reliability](docs/MEASURED-RELIABILITY.md).

## Architecture

```mermaid
flowchart LR
  Browser["Browser<br/>React"] -->|HTTPS| Gateway["Gateway<br/>Caddy"]
  Gateway -->|sign-in, PKCE| Keycloak
  Gateway -->|"API, streamed answers"| API["Django API"]
  API -->|"checks signature, role, owner"| Keycloak
  API --> DB[("PostgreSQL<br/>+ pgvector")]
  API --> Cache[("Redis<br/>cache, limits")]
  API --> Models["Ollama<br/>local models"]
  Broker[("Redis<br/>queue")] --> Worker["Celery worker"]
  Worker --> DB
  Worker --> Models
```

How documents are read, how an answer is made and how background work recovers, each with a diagram and links to the code: [Architecture](docs/ARCHITECTURE.md).

## Quick start

You need Docker with Compose 2.24.4 or newer, about 5 GB of free memory and 15 GB of disk space.

**Windows**, in PowerShell from the repository folder. It shares the workspace on your private network over HTTPS; [the guide](docs/operations/SELF-HOSTED-NETWORK.md) explains the certificate and accounts:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode Setup
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode Start
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode AddUser -User alice
```

**Ubuntu**, a hardened single server ([guide](docs/operations/STAGING-SERVER.md)):

```bash
python3 deploy/staging/prepare.py setup rag-staging.example.com
```

```bash
echo "OLLAMA_EMBED_MAPPED=1" >> .env.staging && python3 deploy/staging/prepare.py check
```

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml up -d --build --wait
```

Then download the two models and create the first account as the guide shows. `OLLAMA_EMBED_MAPPED=1` is a safety margin for 8 GB: without it only 60 to 180 MB are left, and in one test the chat model could not start.

**Development** with live reload, Langflow and the older workers uses `docker-compose.yml`; see [Runtime and settings](docs/operations/RUNTIME-SECURITY.md) and the [release guide](docs/release.md).

### What has to run

| Service | Needed for |
|---|---|
| Gateway, API, PostgreSQL, Keycloak, Redis cache, Ollama with `llama3.2` and `granite-embedding:278m` | Everything |
| Celery worker, Redis queue | Background research, workflows, file generation, connected sources |
| Langflow | Only its own route, development stack |
| OpenAI, Claude and other online providers | Never needed. Off until you add a key as a Docker secret ([how](docs/MODEL-PROVIDERS.md)) |

### Where it runs

| Computer | Setup | Tested |
|---|---|---|
| 16 GB, 4 processors | Everything, both experiments | Yes |
| 8 GB, 4 processors | Standard and shipped Research with `OLLAMA_EMBED_MAPPED=1`. Not the evidence route | In containers limited to 7.4 GB together, not on a real server |

## Settings worth knowing

| Setting | Default | |
|---|---|---|
| `OLLAMA_EMBED_MAPPED` | `0` | `1` leaves about 460 MB free where 60 to 180 MB were left before. Same answers. Recommended for 8 GB |
| `RAG_RESEARCH_COMPACT` | `0` | Experiment: more answers in Research, needs `qwen2.5:1.5b`. Wins when both routes are on |
| `RAG_RESEARCH_ROUTING` | `0` | Experiment: the most answers, needs two more models and 6 GB for them |
| `RAG_AI_QUEUE_SECONDS` | `0` | How long a request may wait for the model, up to 120 |

Nothing stored depends on them: set them to `0`, start again, and every document and conversation is still there. All settings: [AI engineering](docs/ADVANCED-AI-ENGINEERING.md#settings).

## When something goes wrong

| What you see | Do this |
|---|---|
| Every Standard answer fails on a small server | Set `OLLAMA_EMBED_MAPPED=1` and start again |
| "Local AI capacity is busy" or an error after 30 seconds | Several people share one model. Set `RAG_AI_QUEUE_SECONDS=90` |
| The first answer takes a minute | The models are being loaded. They stay for 15 minutes after the last question |
| A document stays "failed" | Its reason is shown in the Knowledge Library. Check that Ollama has `granite-embedding:278m` |
| 403 after sign-in | The account has no role: [Roles and access](docs/operations/ACCESS-ROLES.md) |

## Check it yourself

One pass through a running, **disposable** stack: sign-in, upload, both kinds of answer, isolation between people, a killed worker, a missing model, a full queue, a role taken away, deletion:

```bash
python3 scripts/operations/end_to_end.py --url https://rag-staging.example.com --disposable -- docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml
```

The full regression with invented data, as in [CI](.github/workflows): `python3 -B scripts/operations/ci.py`.

## Documentation

| | |
|---|---|
| [Three-minute demo](docs/DEMO.md) and [interview notes](docs/INTERVIEW.md) | Show it and explain it |
| [Architecture](docs/ARCHITECTURE.md) and [API](docs/ARCHITECTURE-AND-API.md) | How it works, with links to the code |
| [Measured reliability](docs/MEASURED-RELIABILITY.md) and [release decision](docs/operations/RELEASE-DECISION.md) | What was measured, and what that allows |
| [Private network](docs/operations/SELF-HOSTED-NETWORK.md), [staging server](docs/operations/STAGING-SERVER.md), [roles](docs/operations/ACCESS-ROLES.md), [backup and restore](docs/operations/STAGING-SERVER.md#backup-and-restore) | Run it |
| [AI engineering](docs/ADVANCED-AI-ENGINEERING.md), [providers](docs/MODEL-PROVIDERS.md), [connected sources](docs/CONNECTORS.md) | Configure it |
| [Five-minute trial](docs/trial/README.md) | Sample documents, what to ask and what to expect |
| [Dependencies](docs/DEPENDENCIES.md) | Versions, known problems and how to update |
| [Maintenance handoff](docs/MAINTENANCE.md) | Known defects, open gates, next actions |

**Cedar Workspace** is a separate edition for a cloud server ([deployment guide](docs/operations/CLOUD-DEPLOYMENT.md)). Nothing here changes or deploys it.

## Limits

- Research quotes facts. It does not summarise well with a small local model.
- One local model serves everybody, one request at a time. On a server limited like the 8 GB one, a written answer took about 12 seconds for one person and 50 when four asked at once, **with short documents**. When the found passages are long, one person waits about 70 seconds, because reading them is the slow part.
- Tables and scanned text are read. Charts and photos are not interpreted.
- The development stack (`docker-compose.yml`) uses HTTP and local passwords. Keep it on your own computer.
