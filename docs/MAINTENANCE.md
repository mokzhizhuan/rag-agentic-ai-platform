# Maintenance handoff

Major features are frozen. This lists what is known to be wrong or unproven, and what to do next. The rules for releasing are in [Release decision](operations/RELEASE-DECISION.md).

## Defects that can be reproduced

| Severity | What happens | How to see it | Next action | Who |
|---|---|---|---|---|
| **High**, small servers | With 3.5 GB for Ollama there is almost no room left beside the chat model. Depending on what ran before, it cannot start, and Standard answers fail | 4 of 6 starts failed in a separate Ollama container right after 150 documents were indexed, none of 6 on the whole stack. The container's `oom_kill` counter shows it | Set `OLLAMA_EMBED_MAPPED=1`; the staging check says so. Decide about making it the staging default | Owner |
| Medium | About half of the questions asked in other words are refused, in every mode | `measure_reliability --questions known_failures --answers research` | A small multilingual cross-encoder in `RAG_CROSS_ENCODER_DIR`, tried on development sets first. Not more prompts | AI engineer |
| Medium | Compact Research sometimes stops one step short: "The regatta starts from Gull Pier" when asked how long that pier is | Sealed sets six and seven, 3 wrong answers in 128 each, most of this kind | Always preferring the longer chain made more errors (6 instead of 3). Needs the better judge above | AI engineer |
| **High**, small servers | Written answers are slow on the small profile: about 12 seconds for one person with short documents, 50 for four, and **about 70 (slowest 91) for one person when the passages are long** (1,600 to 2,300 tokens to read) | `end_to_end.py --load 1 2 4 --mode standard` | Reading the prompt is most of it. A faster processor or a graphics card helps; a shorter prompt made answers worse | Operator |
| Low | Without the shared queue (`RAG_AI_RESOURCES=0`) the compact route slows Standard badly | `research_load.py --mode mixed` | Keep `RAG_AI_RESOURCES=1`, as the self-hosted stack does | Operator |
| Low | The list of connected sources needs 4 database queries per source, 22 ms for five | `core.list_queries_test` shows how to count | Leave it: the operator sets up only a few sources | |
| Medium | Known problems in the base images: 8 critical and 369 high, most in services nobody reaches from outside | [Dependencies](DEPENDENCIES.md#container-images) | Next Keycloak 26.8 release, rebuild monthly, judge the rest before a public server | Security reviewer |

### Fixed on 27 December 2026

| What was wrong | Evidence | Test |
|---|---|---|
| A conversation with more than 200 messages opened without its newest ones | 60 of 260 messages hidden | `core.list_queries_test` |
| Default Research answered for another day or a similar name | 5 of 17 near misses, now 0 | `knowledge.compact_route_test` |
| Libraries that read uploads had known problems | 162 reports, now 9 that do not apply or have no fix | [Dependencies](DEPENDENCIES.md) |
| The same commit could install other versions on another day | `openai` 2 became 3 | `backend/constraints.txt` |
| The written restore steps deleted a database without asking what was in it | `DROP DATABASE` in the guide | `scripts/operations/backup_test.py` |
| The app's `queue` time was always 0 for Research, and nothing showed why an answer was slow | Log of a loaded stack | `core.latency_parts_test` |
| The workflow list needed one query per workflow | 51 queries and 38 ms, now 2 and 5 ms | `core.list_queries_test` |

### Found by the trial and still open

| Severity | What happens | Retest | Next action | Who |
|---|---|---|---|---|
| **High** | A report from Create Studio can state a replaced rule as if it were current. Same files, same request: all five facts right in one run, the amendment missing in the next | `trial.py --only report` | Do not use it for documents in several versions. Build the text from cited Research answers instead | AI engineer |
| Medium | Such a report names no source, also when asked to | the same | The same | AI engineer |
| Medium | Standard refuses many simple questions about tables and dated rules | `trial.py --only standard` | A stronger chat model; not more prompts | Owner |
| Medium | Research answers for a near match with another name: 黑陶窑 for 白瓷窑 | `measure_reliability --questions trial1 --answers research` (opened now) | The better judge above | AI engineer |
| Low | A new version does not replace the old file. Both count until the old one is deleted; statements without a date are then shown as a disagreement | `trial.py --only replaced` | Decide whether to add "replace" | Owner |
| Low | Spreadsheet formulas are shown, not worked out | `trial.py --only invoice` | Documented | |
| Low | An order hidden in a document can make Standard refuse, because it takes the planted value for a second source | `trial.py --only company` | Accepted: security handbooks have to stay readable | |

### Fixed by the trial

| What was wrong | Test |
|---|---|
| Research gave the replaced hotel rule, because the PDF had glued a heading to it | `knowledge.trial_findings_test` |
| Asked for the net amount, Research gave the total | the same |
| Amounts lost their currency | the same |
| Rows of Word tables and spreadsheets reached the model without column names | the same |
| A picture without readable text counted as ready | the same |
| Create Studio used an order hidden in an attached file, and a "short briefing" had ten chapters | `artifacts.trial_findings_test` |

## Open gates

| Gate | Severity | What is missing |
|---|---|---|
| 103 of 128 right on a sealed set | Blocks both experiments | Best result: 101 once, then 93 and 99 |
| Human review | Blocks every release claim | Nobody has signed a sheet. `review_cases --answers` writes blind ones |
| A real 8 GB server | Blocks private staging | One day of use on the server, with swap off, watching `oom_kill` |
| Private historical evaluation | Known gap | `historical-evaluation` needs a private file that exists only on the owner's computer |
| Live identity checks, a restore on the real server, an outside security review | Blocks public production. The restore was rehearsed with invented data on 27 December ([how](operations/STAGING-SERVER.md#backup-and-restore)) | See the checklist in the release decision |

## Routine

- **Before a change to answers:** seal a new set. All of `holdout2` to `holdout7` are used up and must not be tuned on.
- **After any change:** `python3 -B scripts/operations/ci.py`, then [`end_to_end.py`](../scripts/operations/end_to_end.py) against a disposable stack. All 19 checks have to pass in one run; they need the real models, so CI does not run them.
- **Updating Ollama or a model:** measure memory again. The limits above hold for Ollama 0.13.5.
- **Going back:** set `RAG_RESEARCH_COMPACT` and `RAG_RESEARCH_ROUTING` to `0` and start again. No migration, nothing to reindex.

**Automatic trial:** [`docs/trial`](trial/README.md). All 17 checks have to pass; the number of right answers is reported separately.

The files `invalid.exe`, `invalid.pdf`, `invalid.docx`, `network_test.docx`, `safety_test.pdf` and `maintenance_test.md` in the main folder are old upload tests. They were left alone; delete them if nobody needs them.
