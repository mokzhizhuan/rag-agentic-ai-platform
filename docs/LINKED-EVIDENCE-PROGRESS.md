# Linked evidence, roles and durable research: progress

Branch `feature/linked-evidence-and-role-enforcement`, from `main` at `be30c627e7bba505defe526f4a542de79655beb9`. Resume from **Next action**.

## Test commands

Backend, from `backend/` with PostgreSQL 16, pgvector and Tesseract (eng, chi_sim, jpn, kor). Every test names the roles of its people:

```bash
RAG_ACCESS_MODE=enforce python manage.py test <module> --noinput
```

Groups are in `scripts/release/suite_inventory.py`. Six tests of rules behind the role check use shadow mode and say so.
Setup rules, from the repository root: `PYTHONPATH=backend python scripts/operations/runtime_source_test.py` and `python scripts/operations/staging_compose_test.py`.
Frontend, from `frontend/`: `npx tsc -b`, `npm run i18n:check`, `npm run build`.

## Done

- Links through tables, following sentences and second names; a calibrated local model judges which chain answers.
- Roles enforced on every route and in every worker, with revocation, preflight and commands.
- Research runs with leases, kept judgements, retries and searches at the same time.
- Git adapter with paged listings, run against a real Gitea server. One trace ID from request to worker, model and log.
- Full staging stack in containers with roles, a killed worker and a stopped queue; upgrade from `be30c62` and back.
- Third sealed set measured once: 72 of 96 correct, 33 of 40 linked.

## Rules for the question sets

Do not tune on `holdout2`, `holdout3` or `holdout4`. All have been measured. Seal a new set before the next change that should be compared.

## Not available here

Human reviewers, a graphics card, a real server and domain, IPv6, GitHub Enterprise, Cedar's repository and billing.

## Next action

Reworded questions are on hold ([decision](operations/RELEASE-DECISION.md)). Improve the judging step on opened sets, seal a new set, then measure once. Two people should review answers blind (`--labels-key`).
