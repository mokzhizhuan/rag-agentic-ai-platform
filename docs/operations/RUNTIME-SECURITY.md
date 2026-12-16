# Phase 13.14-13.15: local runtime and scoped hardening

## Scope

An optimized local Windows development profile, not production deployment.
No new monitoring service, database migration, Python package or paid provider.
Keep the existing PostgreSQL, Redis and Langflow volumes and original credentials.

## Before activation

- Confirm the existing encrypted private configuration backup is usable. Do not
  upload `.env`, secret files, or raw rendered Compose config. Keep all work idle,
  including direct chat streams, direct Langflow workflows and other clients.
- Do not run multiple lifecycle scripts or edit `.env` concurrently. These are
  operator-supervised operations; the DB idle preflight cannot detect every
  synchronous request or external workflow.
- `SelfTest` exercises a synthetic dotenv merge without touching `.env` or Docker.
- `Persist` explicitly updates eight allowlisted nonsecret settings in the existing
  ignored `.env`; it does not create credentials or reset a database. It rejects
  duplicate/noncanonical managed assignments and unsupported multiline syntax.
  Existing nonmanaged lines are retained. The file is written as UTF-8 without BOM;
  an ACL-matched same-directory temporary file is replaced atomically on Windows.
  An interrupted process may leave an ignored private temporary file. Inspect or
  remove only that file locally after confirming the original `.env` is intact.
- Shell variables can still override Compose dotenv values. `Start` and `Restart`
  set the approved values in their process; `Validate` detects conflicting inherited
  values. Do not use alternate Compose files, env-file overrides or project names.

## Commands (Windows PowerShell 5.1)

From the repository root, each command can run in a separate PowerShell process:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode SelfTest
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode Persist
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode Start
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode Validate
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode Verify
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/runtime.ps1 -Mode Regression
```

`Status` displays service/resource snapshots without changing configuration.
`Stop` checks idle state and stops services in order; it does not remove volumes.
`Restart` stops and starts the full normal profile. `LowMemory` starts the same
optimized configuration with Langflow stopped; use `Start` to restore Langflow.
The low-memory mode does not persist Langflow exclusion: ordinary Compose startup
or normal `Start` includes it again. No hard JVM or Langflow limits are imposed.
If a step fails, stop and inspect local output; do not run destructive cleanup.
The startup runner refuses active legacy workers or a busy known DB queue. If
legacy workers are active, establish idle state and stop them explicitly first.

## Persistent configuration

The committed `scripts/operations/runtime-settings.json` contains only approved
nonsecret values. The normal profile activates Redis cache and broker, Celery,
quotas, API-only connection pooling (max four) and AI resource admission.
The two polling services require the `phase13-legacy` profile and polling mode.
Existing command-level execution-mode checks remain in place. Shared worker
configuration uses YAML anchors rather than profile inheritance through extends.
Historical Batch 3-7 scripts explicitly include the legacy profile for status
and targeted operations. They are historical verification/transition tools, not
normal startup commands. Do not use historical RestorePolling with the optimized
persisted profile; a deliberate mode transition requires updating both settings
and service selection, outside this optimized-only runner.

The normal startup path checks the database and both Redis services, Keycloak
OIDC discovery, backend readiness, Celery delivery observation, and Langflow
HTTP connectivity when selected. The HTTP polling deadline is approximately
180 seconds per endpoint (plus final request duration); Docker operations and
Python process startup do not have a global deadline. The worker probe is bounded
by an attempt count, not a complete wall-clock deadline. `Verify` uses Batch 7
smoke checks, pip consistency and synthetic configuration checks; `Regression`
uses the existing local development regression with legacy feature flags disabled.

The runner renders Compose JSON internally with the managed shell variables
removed to verify that .env alone selects the normal profile and flags. It does
not start unrestricted Compose merely to test persistence. Raw rendered config
is never intentionally printed or stored; it contains credentials. `Validate`
compares the persisted settings, inherited overrides and actual backend/worker
flags. Runtime logs from other tools still require local secret review.

## Scoped security checks

- API and all worker definitions set `no-new-privileges:true`.
- No broad host networking, privileged mode or Docker socket mounts in the
  rendered normal service model; published ports must bind to 127.0.0.1.
- Cache/broker networks remain internal. API remains outside broker network;
  Celery retains broker access. The runtime checks inspect selected container
  security options and network membership rather than raw container inspect.
- Existing provider secret mounts, Keycloak JWT validation, owner isolation and
  minimal health responses retained. Batch 7 smoke checks anonymous protection.
- `.env` must be Git-ignored and untracked for Persist. Existing backend/frontend
  Docker ignore files exclude sensitive local inputs. No credential rotation.
- `pip check` is dependency consistency, not a vulnerability scan.

## Resource strategy and limitations

The prior Batch 7 snapshot summed to 1864.486 MiB (~1.82 GiB), including Langflow
854 MiB and Keycloak 331 MiB. Removing duplicate workers and optionally stopping
Langflow are reversible changes; container and host snapshots are observational.
The runner warns below 1 GiB available physical RAM, not a guaranteed threshold.
No actual memory-pressure admission controller, new heap limits, or measured
performance gain is claimed. Existing Docker/WSL limits and Celery concurrency
remain unchanged. No additional network/container isolation changes are claimed
beyond the listed restrictions. Service startup still requires working local
Docker images, credentials, existing volumes and Ollama. The checks do not prove
real JWT login, Langflow inference, full request/job recovery, or production
security. Comprehensive deployment hardening remains scheduled after Phase 16.

## Acceptance evidence to collect

- SelfTest output (seven checks); Persist output; normal Start output.
- Validate from a new terminal or clean child process, including persisted
  Compose resolution and running container privilege/flag checks.
- Optional LowMemory and restored Start observations, if actually exercised.
- Verify output, Batch 7 smoke reports and Batch 8 resources/host-memory reports.
- Full regression marker and clean Git checkpoint. Keep raw reports private.

## Verified local acceptance results

Date: 2026-12-09
Batch: Phase 13.14-13.15
Scope: Local development

### Runtime verification

- Persistent nonsecret feature configuration: passed
- Fresh-session Compose configuration resolution: passed
- Rendered Compose security validation: passed
- Controlled sequential startup: passed
- Backend readiness: passed
- Backend feature flags: passed
- Celery feature flags: passed
- Final runtime validation: operator verified
- Dependency consistency: operator verified
- Backend Docker privilege restriction: present
- Celery Docker privilege restriction: present
- Backend Linux NoNewPrivs: 1
- Celery Linux NoNewPrivs: 1
- Legacy polling workers: excluded from normal startup

### Operational acceptance

- Live HTTP acceptance checks: 10/10 passed
- PostgreSQL readiness: passed
- Configured Redis cache: passed
- Redis broker connectivity: passed
- Protected diagnostics: passed
- Keycloak connectivity: passed
- Ollama connectivity: passed
- Langflow connectivity: passed
- Matching structured request events: 3/3
- Celery activity state: idle
- Celery activity age: 1.39 seconds
- Paid AI calls during smoke: none

### Regression

- Historical evaluation tests: 197/197 passed
- Frontend regression tests: 149/149 passed
- Django system check: passed
- Migration consistency: no changes detected
- Frontend production build: passed in 3.48 seconds
- Full development regression: passed

### Operational measurements

- Liveness request 1: 0.297 ms
- Liveness request 2: 0.301 ms
- Readiness request: 6.244 ms
- Keycloak connectivity: 392.87 ms
- Ollama connectivity: 351.03 ms
- Langflow connectivity: 98.89 ms

### Runtime resource snapshot

- Backend: 263.5 MiB
- Celery worker: 264 MiB
- Redis broker: 6.836 MiB
- Redis cache: 5.355 MiB
- Frontend: 108.4 MiB
- Langflow: 886.4 MiB
- Keycloak: 363.5 MiB
- PostgreSQL: 80.24 MiB
- Total sampled container memory: 1978.231 MiB
- Approximate total: 1.93 GiB
- Separate smoke snapshot: 1977.368 MiB
- Host usable physical RAM: 7730500 KiB
- Host available physical RAM: 833260 KiB
- Host total virtual memory: 31635072 KiB
- Host available virtual memory: 11299736 KiB

### PowerShell compatibility correction

- Initial runtime validation incorrectly rejected the
  configured Docker privilege restriction.
- Manual Docker inspection confirmed the restriction
  on the backend and Celery worker.
- Linux PID 1 reported NoNewPrivs: 1 in both containers.
- Validator corrected to inspect individual option strings
  instead of parsing a JSON array.
- Linux process-level verification added.
- No security restriction was removed.
- No container recreation was required for the correction.

### Resource optimization decisions

- Langflow retained in normal operation.
- Optional LowMemory mode implemented.
- Existing Keycloak JVM settings retained.
- Existing Redis memory limits retained.
- Celery concurrency remains one.
- No aggressive new memory caps imposed.
- No additional infrastructure containers introduced.

### Limitations

- Independent resource snapshots are not controlled benchmarks.
- Normal-mode memory reduction has not been demonstrated.
- LowMemory mode was not live-tested in the supplied reports.
- Full shutdown and restart cycle remains separately unverified.
- Connectivity probes do not prove successful AI inference.
- Real JWT login was not exercised by the smoke runner.
- No comprehensive vulnerability scan was performed.
- Dependency consistency is not vulnerability verification.
- Idle preflight cannot detect every synchronous operation.
- Manual Docker commands can bypass runtime safeguards.
- Persistent configuration resolution was tested without
  requiring a complete host reboot.
- Full production security hardening remains deferred.
- Raw operational reports remain outside Git.

### Next batch

Phase 13.16-13.17: CI/CD automation, release validation,
Phase 13 acceptance and final development checkpoint.
