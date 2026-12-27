# Maintenance handoff

Major features are frozen. This lists what is known to be wrong or unproven, and what to do next. The rules for releasing are in [Release decision](operations/RELEASE-DECISION.md).

## Defects that can be reproduced

| Severity | What happens | How to see it | Next action |
|---|---|---|---|
| **High**, small servers | With 3.5 GB for Ollama there is almost no room left beside the chat model. Depending on what ran before, it cannot start, and Standard answers fail | Not every time: 4 of 6 starts failed in a separate Ollama container right after 150 documents were indexed, none of 6 on the whole staging stack. It also failed there when the compact route was switched off together with this setting while its judge was still loaded. The Ollama container's `oom_kill` counter shows it | Set `OLLAMA_EMBED_MAPPED=1`; the staging check says so. Decide about making it the staging default |
| Medium | Both experimental routes miss about half of the questions asked in other words | `measure_reliability --questions development6 --answers research` with a route on | A small multilingual cross-encoder in `RAG_CROSS_ENCODER_DIR`, tried on development sets first. Not more prompts |
| Medium | Compact Research sometimes stops one step short: "The regatta starts from Gull Pier" when asked how long that pier is | Sealed sets six and seven, 3 wrong answers in 128 each, most of this kind | Always preferring the longer chain made more errors (6 instead of 3). Needs the better judge above |
| Low | Without the shared queue (`RAG_AI_RESOURCES=0`) the compact route slows Standard badly, up to 124 seconds for four people | `research_load.py --mode mixed` | Keep `RAG_AI_RESOURCES=1`, as the self-hosted stack does |
| Low | The app's `queue` time shows 0 for Research | Load metrics page | The value is lost between the steps of a run; carry it in the run's state |

## Open gates

| Gate | Severity | What is missing |
|---|---|---|
| 103 of 128 right on a sealed set | Blocks both experiments | Best result: 101 once, then 93 and 99 |
| Human review | Blocks every release claim | Nobody has signed a sheet. `review_cases --answers` writes blind ones |
| A real 8 GB server | Blocks private staging | One day of use on the server, with swap off, watching `oom_kill` |
| Private historical evaluation | Known gap | `historical-evaluation` needs a private file that exists only on the owner's computer |
| Live identity checks, a live restore, an outside security review | Blocks public production | See the checklist in the release decision |

## Routine

- **Before a change to answers:** seal a new set. All of `holdout2` to `holdout7` are used up and must not be tuned on.
- **After any change:** `python3 -B scripts/operations/ci.py`, then [`end_to_end.py`](../scripts/operations/end_to_end.py) against a disposable stack.
- **Updating Ollama or a model:** measure memory again. The limits above hold for Ollama 0.13.5.
- **Going back:** set `RAG_RESEARCH_COMPACT` and `RAG_RESEARCH_ROUTING` to `0` and start again. No migration, nothing to reindex.

The files `invalid.exe`, `invalid.pdf`, `invalid.docx`, `network_test.docx`, `safety_test.pdf` and `maintenance_test.md` in the main folder are old upload tests. They were left alone; delete them if nobody needs them.
