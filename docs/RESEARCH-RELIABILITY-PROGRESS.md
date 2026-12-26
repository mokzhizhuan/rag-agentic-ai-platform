# Research reliability: progress

Branch `feature/research-reliability`, from `main` at `f6fc08a9c03d629b9352d9ca7660212f79b33351`. Resume from **Next action**.

## Test commands

Backend, from `backend/` with PostgreSQL 16 and pgvector: `python manage.py test <module> --noinput`. Groups are listed in `scripts/release/suite_inventory.py`.
Frontend, from `frontend/`: `npx tsc -p tsconfig.dashboard-test.json`, then `node --test tests/dashboard.test.cjs`; `npm run i18n:check`; `npm run build`.

Setup and deployment rules, from the repository root: `PYTHONPATH=backend python scripts/operations/runtime_source_test.py`.

## Done

- Dashboard counts only explicit successes; errors, cancellations and unknown results are separate and lead to the runs.
- Research answers: planned searches, evidence links, visible conflicts, checked claims, safe refusal.
- Provider cooldowns shared between processes, call reservations settled once, no second attempt after text was shown.
- Memory controls and expiry; research runs that stop, continue and survive a lost worker.
- Two local tools over the official MCP SDK with approvals bound to one exact request.
- 48 labelled questions in four languages, seven methods, gates, label import and the Benchmarks card.
- Owner isolation on every route, audit code kept outside the server, restore check, hardened staging overlay run with real containers.

## Blockers

None. Not available here: a graphics card, real provider keys, a real domain, IPv6, human reviewers.

## Next action

Record the answer measurement in `docs/MEASURED-RELIABILITY.md`, run every test group, review the final diff.
