# Evidence, scans and connected sources: progress

Branch `feature/evidence-quality-and-connectors`, from `main` at `57e53764463f5f6dbd886b0e3022063c64c5d8eb`. Resume from **Next action**.

## Test commands

Backend, from `backend/` with PostgreSQL 16, pgvector and Tesseract (eng, chi_sim, jpn, kor): `python manage.py test <module> --noinput`. Groups are in `scripts/release/suite_inventory.py`.
Setup rules, from the repository root: `PYTHONPATH=backend python scripts/operations/runtime_source_test.py` and `python scripts/operations/staging_compose_test.py`.
Frontend, from `frontend/`: `npx tsc -b`, `npm run i18n:check`, `npm run build`.

## Done

- Reader that answers from matching statements, table cells and links, with reasons for refusals.
- Time per step, shared running embeddings, measurement with several people at once.
- Tables, scans and pictures with page, row and outline; uncertain digits are never used.
- Read-only folder source and repository adapter, incremental sync, immediate withdrawal of access.
- Two development sets, two sealed sets, paired comparison, blind review by people.
- Manifest, encrypted restore rehearsal, release decision.

## Question sets

| Set | State |
|---|---|
| `holdout` | Opened once on 26 December 2026 (60% correct), used for fixes afterwards |
| `holdout2` | Sealed before those fixes, measured once |

Do not tune on `holdout2`. Seal a new set for the next release candidate.

## Not available here

Human reviewers, a graphics card, a real server and domain, IPv6, real repository servers and tokens.

## Next action

Open a pull request when asked. Then: two people review answers blind, and linked questions (5 of 16) are the weakest part to improve, with a new sealed set.
