# Batches 7–12: advanced AI engineering

All features are opt-in and run on CPU. Existing retrieval, chat and lab paths behave as before. Migrations `knowledge.0008`–`0011` only add tables.

| Batch | Code (`backend/knowledge/`) | What it does |
|---|---|---|
| 7 | `ml_search`, `bm25`, `neural_rerank`, `embedding_cache` | BM25 that also handles Chinese, Japanese and Korean, a small neural reranker, cached query embeddings, stage timings |
| 8 | `graph_store`, `entity_extraction` | Entity graph stored in PostgreSQL, 1–3 hop retrieval with the path to each passage |
| 9 | `adaptive_agent` | LangGraph loop: retrieve, grade, escalate, answer, verify, or abstain |
| 10 | `model_router` | Cheapest capable model first, circuit breaker, daily token and cost limits per owner |
| 11 | `evaluation_stats`, `ai_observability` | Confidence intervals, significance, calibration, regression gate, run metrics |
| 12 | `governance`, `benchmark_production` | Prompt-injection screening, personal data kept off cloud models, tamper-evident audit log, load test |

API: `POST /api/knowledge/ai-search/` with `question`, `ids` (1–20) and `mode` (`ml`, `graph` or `agent`). `agent` also accepts `"answer": true`. `GET /api/knowledge/ai-metrics/?days=7` returns the caller's own metrics. The interface is **Retrieval Lab → AI search**.

## Settings

| Variable | Default | Purpose |
|---|---|---|
| `RAG_MODEL_ROUTES` | the `OLLAMA_CHAT_MODEL` alone | JSON list: `name`, `model`, `tier` (1–3), optional `input_cost`/`output_cost` in dollars per million tokens, `endpoint` (`local` or `cloud`) |
| `RAG_DAILY_TOKENS` | `200000` | Per owner, UTC day |
| `RAG_DAILY_COST_USD` | `0` | Paid routes stay off at zero |
| `RAG_CLOUD_OLLAMA_URL` | empty | Address for `cloud` routes, which must declare a cost |
| `RAG_RERANKER_WEIGHTS` | shipped weights | File written by `train_reranker --save` |
| `RAG_CROSS_ENCODER_DIR` | empty | Folder with `model.onnx` and `tokenizer.json`; needs `requirements-ml.txt` |
| `RAG_RESEARCH_MODE` | `1` | `0` removes the research answer mode everywhere |
| `RAG_RESEARCH_READER` | `1` | Answer from a matching source statement before asking a model. `0` always asks the model |
| `RAG_EVIDENCE_JUDGE` | `1` | Let the calibrated local model judge which linked statements answer. `0` leaves only the rules |
| `RAG_RESEARCH_REWORDED` | `0` | `1` adds support for questions in other words than the document. It answers far more of them, but on sealed questions it refused too little ([decision](operations/RELEASE-DECISION.md)) |
| `RAG_RESEARCH_ROUTING` | `0` | `1` checks each question only as much as it needs, with a second embedding model and a smaller judge. Needs two more local models; see [below](#the-evidence-route-an-experiment) |
| `RAG_RESEARCH_COMPACT` | `0` | `1` uses a route with one embedding model that leaves the chat model loaded, for small servers. See [below](#the-compact-route-an-experiment) |
| `OLLAMA_EMBED_MAPPED` | `0` | `1` reads the embedding model from its file, so the chat model fits beside it in 3.5 GB. Same answers |
| `RAG_AI_QUEUE_SECONDS` | `0` | Up to `120`: how long a request may wait for the local model. `0` keeps `RAG_AI_WAIT_SECONDS`, at most 30 |
| `RAG_REUSE_JUDGEMENTS` | `1` | Keep the model's yes/no replies for 15 minutes, per person and exact passage text. Numbers only, no text |
| `RAG_SHORT_CALL_TURNS` | `1` | Embeddings and yes/no questions take turns within one process. With `RAG_AI_RESOURCES=1` a queue across processes does this |
| `RAG_RESEARCH_EXPANSION`, `_EVIDENCE`, `_CHARACTERS`, `_SECONDS` | `3`, `8`, `12000`, `90` | Extra searches, passages, text and time per research answer |
| `RAG_ENTAILMENT_MODEL` | empty | Local model that may confirm paraphrases. It stays off until `calibrate_entailment` passes for that exact model |
| `RAG_SHARED_ROUTE_HEALTH` | off, on in the network stack | Shares provider cooldowns between processes through Redis |
| `RAG_ROUTE_CREDENTIAL_LABEL` | `default` | Any label, never a key. Change it after replacing a key so an old cooldown does not apply |
| `RAG_DOCUMENT_LAYOUT` | `1` | Tables, scanned pages and pictures. `0` reads plain text only |
| `RAG_OCR_LANGUAGES`, `RAG_OCR_PAGES`, `RAG_LAYOUT_SECONDS` | `eng,chi_sim,jpn,kor`, `20`, `120` | Languages and limits for text recognition |
| `RAG_SOURCES` | empty | Folders and repositories people may copy files from. See [Connected sources](CONNECTORS.md) |
| `RAG_SOURCE_SYNC_MINUTES`, `RAG_SOURCE_MAX_AGE_HOURS` | `60`, `72` | Time between syncs (`0` stops regular syncs), and how long access counts without being confirmed |
| `RAG_ACCESS_MODE`, `RAG_ACCESS_MAX_AGE_HOURS` | `enforce`, `72` | See [Roles and access](operations/ACCESS-ROLES.md) |
| `RAG_MCP_TOOLS`, `RAG_MCP_APPROVERS` | empty | See [Governed tools](GOVERNED-TOOLS.md#local-tools-over-mcp) |

## Operator commands

Run inside the backend container, for example `docker compose exec backend python manage.py index_graph --owner <subject>`.

| Command | Purpose |
|---|---|
| `train_reranker --live --save /app/reranker.json` | Measure real embeddings on held-out topics and train weights for them |
| `index_graph --owner X` | Index documents ahead of time. Optional: each graph question also indexes up to 20 waiting documents |
| `benchmark_production --owner X --documents 1 2 --question "..."` | P50/P95, throughput and errors; exits non-zero when P95 exceeds `--max-p95-ms` (3000) |
| `ai_governance verify --owner X [--anchor CODE]` | Check the audit chain. Keep the printed code outside the server; passing it later also reveals removed newest events |
| `measure_reliability` | Compare every search method, and answers on request. See [Measured reliability](MEASURED-RELIABILITY.md) |
| `calibrate_entailment` | Decide from labelled pairs whether a model may confirm paraphrases |
| `compare_judges --judges rules llama3.2 qwen2.5:1.5b --trace` | Compare installed judges on the same candidates, and count which step fails first. Downloads nothing; a missing model is reported as pending |
| `calibrate_routing` | Refit the evidence route on opened sets and show what its second look changes |
| `review_cases --questions SET --package FOLDER` | Write sheets on which people check test questions; `--count` counts only rows a person signed |
| `score_answers shipped=a.json candidate=b.json` | Score answers saved with `measure_reliability --predict` together, against gates fixed before the run |
| `calibrate_judge` | Measure and refit the evidence judge for the current models |
| `access` | Check roles before relying on them, or end one person's access. See [Roles and access](operations/ACCESS-ROLES.md) |
| `check_restore` | Read-only check of owners, files, audit history and unfinished work after a restore |
| `ai_governance purge --run-days 90 --audit-days 365` | Apply retention |

`python -m knowledge.evaluation_stats --save run.json` stores a benchmark run; `--previous run.json` exits with code 2 on a regression.

## How a research answer is made

1. The question is split into parts, and each part becomes a need: the thing, the property, and the kind of value (money, time, person, place and so on).
2. **Rules** look for a sentence or table cell where all three fit, or follow a link: "made by Tanaka Industrial", then a statement *about* Tanaka Industrial. Links can start or end in a table row, continue a sentence ("Its battery comes from …") or go through a second name. At most three statements.
3. The rules answer alone only when every word of the question is accounted for.
4. Otherwise the code builds every possible chain and **a small local model judges up to four of them**: "do these facts state the answer to exactly this question?" Its probability and the closeness in meaning give one score; below 0.6 there is no answer. With `RAG_RESEARCH_REWORDED=1` the code reads ten passages instead of six and the model judges up to five chains. It replies yes or no, and never writes. A score weighs its reply, how much better it is than the reply to the runner-up, the closeness in meaning, the language, and whether the kind of value fits. When the reply was not certain, a second and stricter question about the best chain has to agree too.
5. What the model cannot override: a product code or name that differs, another thing of the same kind, another stated property, a doubtful scanned digit, a fact about a named company or person when nothing links that name to the question (only with `RAG_RESEARCH_REWORDED=1`), a source the person may not read.
6. Dated rules are compared by code; the model never sees their dates. The day a rule *applies from* counts, not the day it was published. A question about a past date gets the rule of that date, an expired rule is not used for today, and a document that says it replaces another one wins. Older versions are marked as replaced. Different values without dates are shown side by side.
7. Every statement is checked again before it is shown: its citation exists, the cited text contains it, and every step of a link is cited too. One statement that fails withholds the answer. The response lists this under `support`, as coverage, not as correctness.
8. Everything shown is copied from a source and checked for access once more. Otherwise the answer is a refusal with its reason, and the possible matches when more than one fits.

Explanations ("how do I…", "summarise…") are the only text a model writes. It must still match the sources.

**The score belongs to two models**, `granite-embedding:278m` and `llama3.2`. With other models, or with `RAG_MODEL_ROUTES`, only the rules answer. `python manage.py calibrate_judge --save new.json` measures another pair in about 10 minutes, on questions that are not sealed. It needs Ollama 0.12.11 or newer.

**Saved answers** are checked again when they are opened. If a cited document was deleted or now belongs to someone else, a research answer is hidden, because it quotes that document. Other answers stay, without the excerpts. The stored rows do not change.

## The evidence route, an experiment

Off by default, and [on hold](operations/RELEASE-DECISION.md). **It needs 6 GB for models alone, so do not use it on an 8 GB server.** `RAG_RESEARCH_ROUTING=1` replaces step 4 above, inside Research only:

| Route | When | Cost |
|---|---|---|
| Rules | Every word of the question is accounted for | No model |
| `direct` | One chain is well ahead, fits the asked kind of value, and the judge is at least 90% sure | One short call |
| `clear`, `compared` | `bge-m3` puts up to five chains in order; the judge looks at three at most and stops at a clear one | One embedding call, up to three short calls |
| `second_look` | Likely, but not certain | One more short call, in another wording |
| `none_close`, `refused` | Nothing is good enough | The answer is a refusal |
| `unchecked` | A model did not answer | Said as such. It is never shown or counted as "not in your documents" |

The judge is `qwen2.5:1.5b`. It never writes text, and no model can overrule these checks: a missing asked value ("the store is run by Hannah Cole" is no phone number), another thing of the same kind, or a fact about a name that nothing links to the question. The log line `ai.route` holds the route, the number of calls and the model name, never text.

To try it, install the two models, allow four loaded models and switch it on. Windows PowerShell, with Ollama on the computer:

```powershell
ollama pull qwen2.5:1.5b; ollama pull bge-m3
```

```powershell
[Environment]::SetEnvironmentVariable('OLLAMA_MAX_LOADED_MODELS','4','User')
```

Restart Ollama, add `RAG_RESEARCH_ROUTING=1` to `.env.network` and start the workspace again. On an Ubuntu server with at least 12 GB, raise the memory limit of `ollama` in `compose.staging.yml` to 6 GB, add both settings to `.env.staging`, start the stack again, then:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec ollama ollama pull qwen2.5:1.5b
```

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec ollama ollama pull bge-m3
```

Remove the setting, or set it to `0`, to go back at once. Nothing is stored that depends on it.

## The compact route, an experiment

Off by default, and [on hold](operations/RELEASE-DECISION.md). It wins when `RAG_RESEARCH_ROUTING` is on too. `RAG_RESEARCH_COMPACT=1` works like the route above, with these differences:

- No second embedding model. Statements are ordered by the vectors the documents already have, so nothing is indexed again.
- The judge gets one instruction for what counts and what does not, sees at most four chains, and a stricter second question when unsure.
- A weekday in a question is a time and not a name, "Dr. Slater" is not cut in two, and a rule for weekdays never settles a question about Sunday.
- All model calls of one question share one turn in the queue, first come, first served, together with Standard. A full queue is an error, never "not in your documents".
- The judge and the embedding model are read from their files. When memory is short they give way, and the chat model stays.

To try it, install the judge. Windows PowerShell, with Ollama on the computer:

```powershell
ollama pull qwen2.5:1.5b
```

Ubuntu, with the bundled Ollama:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec ollama ollama pull qwen2.5:1.5b
```

Add these lines to `.env.network` (Windows) or `.env.staging` (Ubuntu) and start the workspace again:

```text
RAG_RESEARCH_COMPACT=1
RAG_AI_QUEUE_SECONDS=90
```

Set both to `0` and start again to go back. Nothing is stored that depends on them.

## Background research

- The run saves its state after each search and each judgement. After a crash another worker continues; judgements are kept, and text that a model may already have written is not asked for again.
- Every claim has a new lease, so a worker that was thought lost cannot write over its successor.
- When search or the model is away, the run waits 30 seconds, 2 minutes, then 10 minutes. After that it finishes with what the rules find.
- Parts of a question are searched at the same time, three at most, within one time limit, and merged in a fixed order.
- Access is checked when a worker takes the run and before its result is kept.

## Following one request

Each request gets an ID, returned as `X-Request-ID`. Background work keeps it, and so do the log lines, the model ledger and the run history of everything it causes. The log holds no questions, names or text, and a failing log or history never stops an answer.

**AI search → Load metrics** shows typical and slowest times per step, the wait for the model, why there was no answer, and after which step a run stopped.

## Tables, scans and pictures

- PDF text is used when a page has any. Only pages without it, and PNG or JPG files, go through local text recognition (Tesseract) in English, Simplified Chinese, Japanese and Korean.
- Ruled tables keep their column names, also on the next page and under merged headers. Tables without lines are read as plain text.
- Uncertain digits are marked and never used as an answer. A product code misread on a Korean or Chinese page may lead to a refusal.
- Files are opened in a separate process without passwords or write access, with limits: 100 pages for tables, 20 scanned pages, 24 million pixels, 2 minutes.
- Charts, photos, handwriting and formulas are not interpreted.
- Documents uploaded earlier are not read again by themselves. Delete and upload a file to get its tables.

## Measured results

Offline benchmark: 152 synthetic questions in four languages, tested on topics the reranker never saw. **Similarity is simulated with character overlap, not a real embedding model.**

| Same-language questions (80) | Recall@1 | MRR |
|---|---:|---:|
| Batch 1 advanced ranking | 91.2% | 0.950 |
| BM25 | 93.8% | 0.963 |
| Fusion with BM25 | 95.0% | 0.975 |
| Neural reranking | 97.5% | 0.988 |

- Neural reranking won 5 questions and lost none against Batch 1 (p = 0.0625). That is promising, not statistically significant.
- Cross-language recall is 0% offline because the simulation cannot match across languages. The live run below measures it.
- Confidence separates answerable from unanswerable questions with AUROC 0.986. Average calibration error is 12 points, mostly under-confidence.

The same questions with real Ollama embeddings and the shipped reranker weights:

| Embedding model | Same-language Recall@1 | Cross-language Recall@1 | Time to embed 252 texts |
|---|---:|---:|---:|
| `nomic-embed-text` (previous default) | 97.5% | 13.3% | 49 s |
| `granite-embedding:278m` (default) | 98.8% | 100% | 11 s |
| `bge-m3` | 98.8% | 98.3% | 76 s |

- With `nomic-embed-text`, Batch 1 ranking scored 91.2% and similarity alone 70%. Neural reranking again won 5 and lost none (p = 0.0625). Weights retrained on live embeddings scored 96.3%, so the shipped weights stay.
- Questions in one language about documents in another need a multilingual embedding model. Retrieval only matches passages embedded with the configured model, so **changing `OLLAMA_EMBED_MODEL` requires re-indexing every document**. See [Models and providers](MODEL-PROVIDERS.md#change-the-search-model).
- Granite reads at most 512 tokens at a time, and Ollama cuts longer text without warning. Chinese, Japanese and Korean passages can exceed that, so longer passages are embedded in overlapping parts and averaged.
- The questions are synthetic and short. Embedding times come from a shared 4-core machine; use them only to compare the models.

Overhead on 2,000 chunks of 768 dimensions, 4 CPU cores, **excluding Ollama time**: warm P95 was 31–85 ms for `ml`, 62–147 ms for `graph` and 140–377 ms for `agent` at concurrency 1–4. Cold P95 was 273–301 ms. Peak process memory was 161 MB.

## Limits

- Shipped weights were trained on the simulation. They held up on three real models with synthetic questions; run `train_reranker --live` after changing the embedding model.
- Graph links mean two passages share a specific entity. They are not verified facts. Extraction is rule-based and misses unquoted Chinese and Korean names.
- Answers must quote complete source sentences, so correct paraphrases are rejected and replaced by an excerpt or an abstention.
- Injection screening and personal data detection are pattern-based and will miss cases.
- The audit chain detects edited or removed events, except removal of the newest ones.
- Limits are checked between steps; a model call already running is not interrupted.
- The PostgreSQL ledger is shared, but route health and caches are per process.
