# Phase 13.16-13.17: CI and local development release gate

Status: implementation candidate; CI execution and local release acceptance are pending.
The accepted release identity is the exact committed and pushed Phase 13 candidate,
not the earlier Batch 8 commit. No production deployment is authorized by this gate.

## Hosted CI

`.github/workflows/regression-ci.yml` runs on pushes to the Phase 13 branch and pull
requests targeting main or that branch. It uses a GitHub-hosted Linux runner,
read-only contents permission, a pinned checkout action, no persisted checkout
credentials, a 45-minute job limit, and cancellation of superseded runs.
Manual dispatch depends on GitHub making the workflow available on the default branch.
Check the account's Actions allowance/budget before pushing. No cloud deployment or
paid model calls are configured. Registry downloads and hosted runner usage still occur.

`scripts/operations/ci.py` refuses local or self-hosted operation and preexisting
.env/secrets. It creates only synthetic credentials and empty provider secret files
on a disposable hosted checkout. It validates all Compose profiles, including normal
optimized selection, and starts only a fresh pgvector database, backend and frontend.
All runtime networks in the CI project are internal; dependencies/images are downloaded
at build time. Keycloak, Redis, Celery, Ollama and Langflow do not run in hosted CI.
Provider integration tests use their existing synthetic/mocked paths. The full test
plan is explicit; only the approved V2 private historical import module is excluded
from hosted CI. This module is mandatory in local release regression.

The workflow writes a test-count summary tied to its checkout SHA, and fails on a
failed command, missing or non-passing test summary, source change or cleanup failure.
A failing synthetic test may print a bounded log tail in Actions; do not add real private
fixtures to the repository. No private local operational logs or backups are uploaded.
The CI-only cleanup removes volumes for its unique disposable project, never the local
application. Do not run ci.py on a developer machine or fake its environment guards.

The existing dependency specifications are not a complete lock: requirements include
ranges and the repository has no frontend package-lock.json. CI builds from the current
Dockerfiles; pip check verifies consistency, not CVE absence or byte-for-byte reproducibility.
A clean hosted build may expose dependency resolution or network differences; investigate
failures rather than skipping suites. The source audit is a heuristic, not history scanning
or proof of no sensitive data. Existing fixture files must be reviewed before public sharing.

## Local release procedure (Windows PowerShell 5.1)

1. Apply the Batch 9 patch on the documented Batch 8 baseline. Verify syntax, source
   tests and the existing optimized runtime. Review and commit only intended files;
   ensure .env and secrets remain ignored. Push the candidate to the Phase 13 branch.
   Check Actions: Phase 13 CI must succeed for the exact full candidate SHA. Record
   that run URL and SHA; do not use a green run for a different commit. A later code
   change requires new candidate evidence.
2. With all jobs/requests/flows idle, run the branch-aware release regression:
   `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/release/regression.ps1 "$releaseReport"`.
   The report directory must be new, absolute and outside the repository. If the
   existing private historical bundle is absent, pass `-HistoricalBundle` with its
   approved local path. It is fingerprint-checked; never substitute synthetic data
   for that private fixture. The report includes SHA-256 hashes and counts for each
   suite and the exact committed candidate. Keep logs outside Git.
3. Prepare a new private, access-controlled backup directory on a healthy drive with
   enough space and a trusted protected secondary destination. Do not put backups on
   a public/shared/cloud-synced folder. The backup includes plaintext private config,
   credentials, media, database and Langflow contents until externally protected.
   Confirm idle synchronous operations and close application clients. Use runtime.ps1
   `-Mode Stop`; then `docker compose up -d --no-deps --wait --wait-timeout 180 db`.
   Leave only db running. The existing release backup tools check active records,
   clients, source identity, media and offline Langflow database integrity. Run
   `scripts/release/backup.ps1 create "$backupDir" -ConfirmPrivateDestination`
   and then `scripts/release/backup.ps1 verify "$backupDir" -ConfirmPrivateDestination`
   in separate Windows PowerShell processes. These commands do not target the source
   DB for restore; the verification uses a disposable isolated PostgreSQL container.
   Preserve failed evidence if a step fails. Do not delete volumes or automatically
   overwrite a prior backup. Copy to the protected secondary destination and verify
   its integrity using SHA-256 before confirming the private backup at the gate.
4. Restore normal services with runtime.ps1 `-Mode Start`; verify actual login/logout,
   a protected API request, a known test-owner RAG question and owner isolation using
   synthetic documents, a local Ollama response, and the configured local Langflow
   workflow (no paid calls). Check Celery/local job behavior as appropriate; do not
   claim a check that was not performed. Do not change configuration or tracked source
   between acceptance and the final gate. When idle again, run:
   `scripts/operations/final-acceptance.ps1 -Mode Live -ReportDirectory "$liveReport"`.
   This runs the Batch 8 verifier and copies newly generated Batch 7/8 safe reports.
   All three local probes, including Langflow, are required in normal release mode.
5. Fetch origin and run the final gate with a new private report directory:
   `scripts/operations/final-acceptance.ps1 -Mode Gate -ReportDirectory "$gateReport" -RegressionDirectory "$releaseReport" -BackupDirectory "$backupDir" -LiveDirectory "$liveReport" -CiRunUrl "$ciRun" -CiCommit "$ciCommit" -ConfirmHostedCI -ConfirmBrowserAcceptance -ConfirmPrivateBackup`.
   Only provide the switches after actually verifying those items. The gate checks
   the exact clean commit/tree, synchronized local origin tracking ref, all required
   regression suite logs and counts, backup payload hashes and isolated restore report,
   live report hashes/correlation IDs and post-restore evidence. Hosted CI and browser
   checks are operator attestations, not independent API or browser automation.
   The gate creates private gate.json. No automatic tag or push occurs.
6. After reviewing all limitations and a passing gate, manually tag that exact commit
   (suggested annotated tag: phase13-local-accepted) and push the tag only. Do not amend
   or add documentation to the gated commit afterward; doing so changes its identity.
   Keep final acceptance evidence outside Git. Phase 14 starts from that checkpoint.

## Consolidated historical measurements

These are earlier accepted development snapshots, not a new controlled Batch 9 benchmark.

| Component | Comparison | Scope |
|---|---|---|
| SQLite embedding cache | 127.035 ms uncached / 0.702 ms hit | Batch 1 isolated temporary benchmark |
| Redis embedding cache | 84.52 ms uncached / 1.54 ms hit | Batch 2 comparable sample; cross-process hit also tested |
| Database connections | 10.65 ms direct / 0.81 ms pooled median | Batch 5 post-index direct vs pooled, 20 observations each |
| Durable background work | Two polling workers / one Celery worker plus broker | Batch 3 execution architecture, not equal-load speedup |
| Runtime memory | Batch 7 ~1.82 GiB / Batch 8 ~1.93 GiB | Independent snapshots, no demonstrated normal-mode reduction |
| AI admission | One covered local inference slot | Batch 6 cross-process lock, process-local circuit breaker |
| Operations | Correlation IDs, liveness/readiness, bounded backend/worker log retention | Batch 7 |
| Runtime security | Persistent settings, legacy profiles, PID 1 NoNewPrivs | Batch 8 |

See the earlier Phase 13 acceptance documents for sample sizes, exact scope and
limitations. No end-to-end speedup, peak memory reduction or production capacity
is established. Langflow low-memory exclusion is implemented but requires its own
live acceptance if used. Keycloak and Langflow hard memory caps were not introduced.

## Remaining limitations

- Hosted CI and Windows runtime/release orchestration need actual execution.
- Historical fixture, real JWT login, real local inference and local Langflow workflows
  remain local acceptance only; CI is not an integration deployment.
- The protected backup gate verifies logical PostgreSQL restore, archive inventories,
  media references and offline Langflow SQLite, not a full application restore on a
  second laptop. Redis broker queue content, GPU models and Docker image distribution
  are not included in that backup; queue must be idle and images/models available.
- The private approved historical test fixture and external model files require their
  own protected recovery copy. Existing backup tooling validates source/config/media/
  database/Langflow archives but not full external-disk health or encryption strength.
- Private reports are operator-controlled evidence, not signed attestations. Hosted CI
  identity and browser success are operator-confirmed; no remote CI API verification.
- No comprehensive vulnerability scan, production WSGI/ASGI/TLS setup, cloud CD,
  sustained load/outage tests, or full penetration testing. Full predeployment review
  remains scheduled after Phase 16.
