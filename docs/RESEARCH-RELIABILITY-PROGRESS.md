# Research reliability: progress

Branch `feature/research-reliability`, from `main` at `f6fc08a9c03d629b9352d9ca7660212f79b33351`. Resume from **Next action**.

## Test commands

Backend, from `backend/` with PostgreSQL 16 and pgvector: `python manage.py test <module> --noinput`. Groups are listed in `scripts/release/suite_inventory.py`.
Frontend, from `frontend/`: `npx tsc -p tsconfig.dashboard-test.json`, then `node --test tests/dashboard.test.cjs`; `npm run i18n:check`; `npm run build`.

## Done

- Dashboard accuracy: explicit success only, separate errors, cancellations, interruptions, pending and unknown; error drilldown.

## Next action

Evidence planning, conflict detection and claim verification.
