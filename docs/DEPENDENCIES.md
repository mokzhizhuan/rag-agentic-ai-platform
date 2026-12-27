# Dependencies

Checked on 27 December 2026. Only names and versions of public packages were sent to the advisory services.

| What | Where the versions are | Checked with | Result |
|---|---|---|---|
| Python, 197 packages | [`requirements.txt`](../backend/requirements.txt) (needed), [`constraints.txt`](../backend/constraints.txt) (exact) | `pip-audit` | 162 known problems in 6 packages before, 9 in 2 after |
| Browser, npm | [`package-lock.json`](../frontend/package-lock.json) | `npm audit` | 1 moderate, does not apply |
| Container images | `Dockerfile`, `compose*.yml` | **Not scanned**: no approved scanner was available | Open |

## What was updated, and why

| Package | From | To | Why it matters here |
|---|---|---|---|
| pypdf | 6.1.1 | 7.4.2 | Opens PDF files people upload. A crafted file could use up time or memory (102 reports) |
| Pillow | 12.3.0 | 13.0.0 | Opens pictures people upload. Memory errors in image readers (43) |
| djangorestframework | 3.16.1 | 3.18.3 | A small request without a sign-in could make a worker use much memory (5) |
| pdfplumber, pdfminer.six | 0.11.8, 20251107 | 0.11.9, 20251230 | Reads tables in PDFs. Loaded an unsafe file format from a local folder (2) |
| requests | 2.32.5 | 2.33.1 | A predictable temporary file name (2) |

Nothing else changed: every other package has the version that ran before. `constraints.txt` is new. Without it, building the same commit on another day installed a new main version of `openai`.

## What is left

| Package | Why it stays | Risk here |
|---|---|---|
| orjson 3.13.0 (8) | No fixed version exists | Low. Tracing and agent libraries use it for the app's own data, not for uploads |
| Pillow 13.0.0 (1) | No fixed version exists | None. The app does not use the function `ImageMath` |
| i18next 25.10.10 (1) | The fix needs two new main versions | None. It needs control over the translation files, which are part of the app |
| Container images | Tags such as `redis:7.4-alpine` move; not scanned | Unknown. Scan with an approved tool before a public server |

## Update one package

Change it in both files, then build and test:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml build && python3 -B scripts/operations/ci.py
```

## Go back

The database is not affected by any of these. Take the old files back and build again. On Windows and Ubuntu:

```bash
git checkout 4f7a75c -- backend/requirements.txt backend/Dockerfile
```

```bash
git rm backend/constraints.txt
```

Then build and start as usual. This brings the known problems back.
