# Phase 11.13 — Final Part 2 development release

**Status: release candidate implemented; target Docker regression, isolated restoration and release gate must pass before tagging.** Baseline: `53927daf0d6f2a04326a1c9aa258f00fbc078136` (`phase11-agentic-ai`). Preserve `v1.0.0-part1` and its history. Proposed Part 2 tag: `v2.0.0-part2`; this is a local-development release, not a production readiness claim.

## A–J scope

| Subphase | Delivered in this candidate | Acceptance |
|---|---|---|
| A | Current source/architecture and route review | Review current README and architecture/API guide. |
| B | Partial event counters shown only when recorded; no `undefined` or invented zero | Pure tests plus browser history inspection. |
| C | Per-tab error/notice state and scoped async setters, dismiss buttons | Chat 400 stays on Chat; switching pages cannot show delayed Chat error on Evaluation. |
| D | Source filename/credential heuristic guard, Docker context exclusions, safe config template | Review current-tree audit; keep actual config private. |
| E | Replace obsolete Phase 1 README with current system guide | Existing environment remains untouched. |
| F | Current API/architecture and explicit release limitations | Compare with code paths and target configuration. |
| G | Sequential selected regression runner, logs, tested Git tree identity and evidence gate | Actual Docker suite, checks and build must pass. |
| H | Quiesced local backup of source, two DBs, private config/media and Langflow volume | Run on protected storage with all writers stopped. |
| I | Hash/archive validation, offline SQLite integrity and isolated logical PostgreSQL restore | Restore to temporary no-network container; never target original DBs. |
| J | Gate verifies release evidence and committed tree; manual annotated Git tag | Operator verifies live UI, restarts services, checks backup copies, runs gate, then tags. |

### Phase 11.12 evidence carried forward

The supplied Phase 11.12 log records commit `53927da` pushed to origin, with local/remote divergence `0 0`. The later browser output records 7/7 deterministic fixtures passing after cleanup, and the database audit records zero active agent runs/open approvals. The original waiting Unknown987 run recovered to the next approval boundary after worker restart; this was accepted instead of the planned calculator case. The cancelled calculator run had no consumed approval or tool dispatch. Both agent interfaces returned a readable HTTP 400 for synthetic credential-like input. Historical evaluation remained accessible (8 runs, 50 captured responses, 250 metric records, 221 numeric scores, 0 failed metric records; 12 provisional and 13 review-required metrics). These are reported observations, not proof of general model accuracy or live five-engine quality. Prior full Phase 11.12 automated total could not be independently reconciled from the supplied logs; this candidate requires a fresh selected regression report instead of inventing a total.

## 1. Prepare the candidate

Use the patch package's `INSTALL.md` to check the baseline, apply the patch and stage only its changed files. Do not use `git add .` or `git clean -fdx`. Previous logs showed two untracked items:

- `frontend/.integration-test-build/`: generated test output; now ignored. No need to delete.
- `pace=cr-at-eol diff --cached --check`: apparent accidental pager output; inspect locally using `Get-Item -LiteralPath` and `Get-Content -LiteralPath ... -TotalCount 10`. Only if confirmed as unwanted output, use `Remove-Item -LiteralPath` on that exact file. If unsure move it outside the repository into your private review directory. Do not delete anything else.

Use `git --no-pager` for diffs. The regression runner accepts staged tracked changes only; unstaged or untracked files cause a stop. Runtime files must be ignored. Never stage `.env`, `secrets/`, `backend/media/`, backup files or private logs. `git diff --cached --name-only` and `git --no-pager -c core.whitespace=cr-at-eol diff --cached --check` should be reviewed before proceeding.

## 2. Regression and frontend acceptance

Run from repository root in Windows PowerShell 5.1. Host Python is not required. Use Windows PowerShell 5.1 and the existing Docker backend Python (3.10+). Host orchestration executes Docker/Git; archive validation and tooling tests run in a short-lived, offline container using the existing backend image. It mounts the repository read-only and the selected private working directory; no Docker socket, Compose environment injection, network or image pull is added. The trusted helper can read the repository (including local config), so run only reviewed source and keep reports private. The original host-Python scripts remain available as an alternative for machines with Python installed. Docker Desktop and the existing Compose services must be available. Do not start simultaneous tests, benchmarks, ingestion, artifact generation or agent work during the regression. No new packages, migrations or model pulls are required for this patch. ExecutionPolicy Bypass applies only to each launched PowerShell process; it does not change the machine policy. Keep the report and backup outside the repo on protected local storage; failed operations may leave private scratch files. The PowerShell path has not been verified on Windows until you run it.

```powershell
docker compose exec -T backend python --version
docker compose ps
$releaseCheck = "$env:USERPROFILE\Downloads\RAG-Platform-Reviews\phase11-13-preflight-$(Get-Date -Format yyyyMMdd-HHmmss)"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/release/selftest.ps1 "$releaseCheck"
docker compose exec -T backend python manage.py shell -c "from chat.models import AgentRun,AgentApproval; from artifacts.jobs import GenerationJob; print('Active runs:',AgentRun.objects.filter(status__in=['queued','running','awaiting_approval']).count()); print('Open approvals:',AgentApproval.objects.filter(status__in=['pending','approved']).count()); print('Active jobs:',GenerationJob.objects.filter(status__in=['queued','running']).count())"
$releaseReport = "$env:USERPROFILE\Downloads\RAG-Platform-Reviews\phase11-13-regression-$(Get-Date -Format yyyyMMdd-HHmmss)"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/release/regression.ps1 "$releaseReport"
Get-Content -LiteralPath "$releaseReport\summary.json"
```

The Windows preflight must print `POWERSHELL / DOCKER PYTHON PREFLIGHT PASS` before regression. It checks the existing image, native command argument quoting, binary stdout (all 256 byte values), candidate source and audit without querying a live database. The runner executes explicit test modules (not every test file or manual smoke command). It uses sequential batches to limit RAM, verifies `ragdb` and absent `test_ragdb` before/after each Django batch, refuses reuse, does not pass `--noinput` or `--keepdb` (stdin closed so an unexpected existing DB cannot be auto-clobbered), disables optional tracing for test processes, and logs only selected commands. It runs the offline Docker Python release-tool tests, 72 explicit backend modules, all seven frontend test files, Django system/migration checks and the production frontend build. Test modules generally mock providers or use synthetic local services; this is not an OS network sandbox. Live/manual cloud tracing and persistence smoke functions are deliberately not executed. Counts are actual test executions, not a cumulative unique-test marketing number. No skips or failures are accepted. A missing/existing test database, timeout, skipped test, or error stops the runner; do not drop databases blindly. Review the failed private log and check for any still-running test process before retrying in a new report directory. The runner hashes each log and records the staged tree identity.

The earlier test output may be sufficient for Phase 11.12, but Phase 11.13 introduces new tests and needs this release candidate's evidence. Do not re-run browser fixture jobs merely to produce a better score.

### Browser checks for the two UI changes

After the build passes, restart frontend only and reload the browser (Ctrl+F5 if necessary):

```powershell
docker compose restart frontend
```

1. AI Chat → Durable Agent → select the historical Unknown987 refinement-rejection run. The approval-pending event should show `Models 0/10` (or the actually recorded subset), **not** `Tasks undefined/4` or `Tools undefined/5`. Full events must retain recorded task/tool/model counts and retrieval coverage. Do not create new approvals just to inspect history.
2. AI Chat → LangGraph → Advanced Agent, Ollama. Submit a fake credential-like string constructed for testing, never a real key. Expected HTTP 400 message is readable and does not echo the token. Go to AI Evaluation. The Chat error must not appear on Evaluation. Returning to Chat may show its own error until dismissed or cleared by the next Chat action. Click Dismiss error. If an asynchronous Chat request finishes after navigating away, its notice stays scoped to Chat, not the destination tab.
3. Open the fixture evaluation panel, refresh and confirm all 7/7 saved cases still pass. Verify previous evaluation history is accessible. Check Diagnostics system readiness, worker process observation and local MCP diagnostic as below. Browser checks are operator-attested; pure frontend helper tests do not replace a React browser test.

Do not test with a real secret or enable paid APIs. If a fixture has aged out of the latest 50 exact-match runs, repeat only the missing case(s) using `docs/phase11-12-system-integration.md`, never delete failures or change scoring. If you have not previously verified each live standard RAG route, use the same synthetic Atlas database question for all five in Ollama Standard RAG and record actual answers; a mocked dispatcher test or reachable Langflow endpoint is not live generation proof. Langflow must have the configured RAG workflow and local embeddings. Do not require OpenAI to pass local release acceptance.

## 3. Commit the tested tree

Only when regression report says `status: pass` and final UI checks are satisfactory, commit the staged tree. Do not edit code after the test report without retesting the changed tree. Suggested command:

```powershell
git --no-pager diff --cached --stat
git --no-pager -c core.whitespace=cr-at-eol diff --cached --check
git commit -m "Phase 11.13: Finalize local release, UI reliability, regression evidence and recovery verification"
git push origin phase11-agentic-ai
git --no-pager log -1 --oneline
git status --short
git rev-list --left-right --count HEAD...origin/phase11-agentic-ai
```

Expected no output from status, and `0 0` divergence. Do not tag yet; backup/restore acceptance remains.

## 4. Create a consistent private backup

**The backup contains live private database records, user identities/password hashes, agent history, documents, workflow credentials, and actual `.env`/secret files. Never upload it to ChatGPT/GitHub, paste its content, or store it in a shared/synced public folder.** Use a trusted encrypted or access-controlled volume with adequate free space; the Python tool does not encrypt files or configure Windows ACLs. Confirm the destination is protected before using the confirmation flag. Keep a separate protected copy and use existing 7-Zip/BitLocker workflow where appropriate. Never put passwords in command arguments or send them to logs. Do not use a previously suspect/damaged drive.

The script covers the standard Compose configuration only (`ragdb`, `keycloak`, PostgreSQL container, default `/app/media` bind, Langflow `/app/langflow` named volume). It fails safely for nonstandard storage, remaining jobs/open approvals, DB clients, missing media, unsupported archive links or missing Langflow SQLite. It does not automatically stop or start live services. Only run during an agreed maintenance window. Check active runs, approvals, jobs and document processing first:

```powershell
docker compose exec -T backend python manage.py shell -c "from chat.models import AgentRun,AgentApproval; from artifacts.jobs import GenerationJob; from knowledge.models import KnowledgeDocument; print('Active runs:',AgentRun.objects.filter(status__in=['queued','running','awaiting_approval']).count()); print('Open approvals:',AgentApproval.objects.filter(status__in=['pending','approved']).count()); print('Active jobs:',GenerationJob.objects.filter(status__in=['queued','running']).count()); print('Processing docs:',KnowledgeDocument.objects.filter(status='processing').count())"
```

All four must be zero. Close browser tabs; stop any other client with write access. Do not interrupt in-flight work. Stop writers and frontend while leaving db running:

```powershell
docker compose stop frontend backend agent-worker generation-worker keycloak langflow
docker compose ps --status running
```

Choose your protected storage path; the following uses a local Downloads directory only as an example **if it is protected and not synced**. Replace it with your actual protected drive/folder if needed. Do not upload this directory.

```powershell
$backupDir = "$env:USERPROFILE\Downloads\RAG-Platform-Backups\phase11-13-$(Get-Date -Format yyyyMMdd-HHmmss)"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/release/backup.ps1 create "$backupDir" -ConfirmPrivateDestination
```

The script refuses to overwrite an existing directory and publishes `manifest.json` only on successful capture. Payloads:

| File | Contents |
|---|---|
| `source.zip` | Git archive of the committed release, with commit comment. Not full Git history. |
| `ragdb.dump` | PostgreSQL custom-format application database, including vector chunks, durable state, events and checkpoints. |
| `keycloak.dump` | Identity database, same subjects as application rows. |
| `config.tar` | Actual `.env` and `secrets/` (private). |
| `media.tar` | Default Django private media directory. |
| `langflow.tar` | Entire stopped Langflow volume from a read-only mount using its existing image. |

All payloads receive SHA-256 and size records. The backup compares table counts/extension versions and vector dimensions before and after capture, checks media references, verifies tar and source archive structure, and runs a private offline Langflow SQLite integrity check. Counts are not a cryptographic comparison of individual database rows; no live write during the backup is an operator requirement. Role/password/ACL/global objects, Docker images, Ollama weights, machine-specific WSL state and full Git history are not part of the logical payload. Keep original environment passwords, use the recorded matching images, and retain corresponding Ollama model versions separately. Do not change embedding models for existing data.

## 5. Verify isolated restoration

Keep existing writers stopped for lower RAM use during this test. Verify backup payload hashes and restore into a **new temporary PostgreSQL container** using the recorded local image (no image download). The container has no published ports, no network, no live bind/named volumes, and an anonymous data volume removed with the container. It uses temporary local trust authentication exclusively in the isolated container. The script creates `ragdb` and `keycloak` inside that new container only, copies each dump to its temporary filesystem using binary-safe `docker cp`, restores both with `pg_restore --exit-on-error`, checks the exact table counts, extension versions, vector dimension inventory and synthetic cosine operation, and checks database media references against the archive. It also validates offline Langflow SQLite including WAL/SHM when present. Nothing is restored into the production/local live Compose DB. Use only your own trusted backup.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/release/backup.ps1 verify "$backupDir" -ConfirmPrivateDestination
Get-Content -LiteralPath "$backupDir\restore-report.json"
```

Expect `ISOLATED RESTORE PASS` and report `status: pass`. Do not call this a full deployment restoration. This test does **not** restore a full separate React/Django/Keycloak/Langflow stack, prove login/token continuity, decrypt Langflow credentials, run restored workflows, verify semantic answers, or prove cross-laptop recovery. For a cross-laptop restore, follow the existing recovery guide, use new volumes/ports/media/config and validate identity/workflow execution before replacing anything. Never use `docker compose down -v` on the working system.

If create/verify fails, preserve the incomplete directory privately, inspect the reported error and keep the original data untouched. No successful restore report is implied. A new isolated verification container has a name beginning `rag-release-verify-` and a label `rag-platform.release-verification=true`. The script removes only the container ID it created in `finally`. If an interruption prevents cleanup, inspect the exact named container (`docker ps -a --filter label=rag-platform.release-verification=true`), confirm it is disposable and stop only it. Do not run volume prune or remove live services/volumes. Rerun into a new protected capture directory if capture is incomplete. Before using a secondary copy, verify each payload digest and report against the manifest; copy the whole directory to protected storage. A local hash manifest is not a signature against a malicious local operator.

## 6. Resume the original services

Whether backup succeeds or fails, return the original services to operation after inspecting status; the backup script never resumes them automatically. Do not recreate or rebuild images just to apply this patch. Use the existing stopped containers:

```powershell
docker compose start keycloak langflow backend
docker compose ps
docker compose exec -T backend python manage.py check
docker compose start frontend agent-worker generation-worker
docker compose ps
docker compose exec -T backend python manage.py system_integration_check
docker compose exec -T agent-worker python manage.py system_integration_check --worker agent_worker
docker compose exec -T generation-worker python manage.py system_integration_check --worker generation_worker
docker compose exec -T agent-worker python -m ai_frameworks.langgraph_agent.mcp_local.diagnostics
```

Confirm Keycloak login and owner-scoped KB, agent fixture 7/7, historical evaluation, and a working synthetic local query. Readiness `reachable` and worker PID observation are not functional proof by themselves. No new model or paid API is needed. The old images may already contain private files from earlier builds because old Dockerfiles copied the entire context. The new `.dockerignore` files prevent common private files and generated output from entering future builds; they do not scrub old layers or audit image registries. Rebuild privately only when needed; do not publish old images or auto-prune them. Dependency versions are not completely locked, so verify any future rebuild.

## 7. Release gate and tag

Keep the regression and backup variables from above (or set them to the exact existing directories). Run after final browser/service checks, private backup and protected secondary copy verification. The gate checks the committed tree, local origin tracking ref, exact passing suite set/log hashes/counts, current-tree source scan, backup hashes, and restore report. The two confirmation flags are operator attestations, not automated verification of browser or encryption. It never creates a tag or uploads data.

```powershell
git fetch origin
git status --short
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/release/gate.ps1 "$releaseReport" "$backupDir" -ConfirmLiveAcceptance -ConfirmPrivateBackup
```

Only if gate prints `status: pass`, review limitations and check the proposed tag is unused locally and remotely:

```powershell
git tag --list v2.0.0-part2
git ls-remote --tags origin refs/tags/v2.0.0-part2
```

If neither exists, create and push the annotated tag (chosen version is a proposal; never overwrite an existing tag):

```powershell
git tag -a v2.0.0-part2 -m "Part 2: Local Agentic AI platform release"
git push origin v2.0.0-part2
git --no-pager show --no-patch v2.0.0-part2
git status --short
```

Do not merge into `main` or force-push tags. The GitHub release/tag contains source only; **do not attach private backups, `.env`, logs or media**. Optional GitHub release notes may summarize features and limitations without private values. The actual annotated tag and push are the operator's explicit final action. The PowerShell scripts retain the original evidence schemas and validation rules; never substitute a partial report or bypass a failed gate.

## Release limitations and technical debt

- Local development only: Django `DEBUG=True`, HTTP, Keycloak `start-dev`, Vite development server, developer-grade credentials and database roles. Production TLS, deployment hardening, least privilege, dependency/vulnerability review and operational security require a separate project.
- Current-tree scan checks filenames and a handful of recognizable credential patterns only. It cannot guarantee absence of secrets, inspect Git history, images or arbitrary content; tracked historical source backups/fixtures remain and should be reviewed before broad distribution. Do not rewrite Part 1 history in this phase.
- No change to agent execution, database schemas, MCP protocol, approval semantics, scoring or RAG algorithms. The UI changes are local display state only.
- Credential detection is not a full DLP system, prompt injection is not eliminated, and independent scope checks are point-in-time. Legacy/advanced/durable persistence have different semantics. In-flight cancellation/recovery is bounded and not a distributed exactly-once guarantee.
- 7/7 fixture acceptance is deterministic synthetic evaluation, separate from RAGAS. Historical provisional/undefined scores remain visible; numerical comparisons require matching configurations. No arbitrary quality or latency claim.
- Host regression is selected, not exhaustive. Real Docker graph/database tests, frontend production build and browser acceptance are required on the target laptop. Restore verification is logical and offline for Langflow, not a complete isolated live application login or cross-laptop restore. Missing RAM hardware issue remains outside scope.
