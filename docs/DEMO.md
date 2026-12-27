# Three-minute demo

Shows a question in other words than the document, an answer linked across two documents and two languages, a conflict that is not hidden, a refusal, a denied access, and measured results. Everything runs on one computer with local models. The documents are invented.

## Before the interview (about 10 minutes)

1. Start the workspace: [network setup](operations/SELF-HOSTED-NETWORK.md) on Windows, or the [staging server](operations/STAGING-SERVER.md) on Ubuntu.
2. Create two people, `alice` and `bob`, with the role `rag-user`.
3. Sign in as `alice`. Under **Knowledge Library**, upload the text files and `boiler-readings.png` from [`docs/demo`](demo), and wait until all are ready.
4. Ask any question once, so the models are loaded.
5. Store the measurement that the last step shows. It takes about 5 minutes. Windows PowerShell:

```powershell
docker compose --env-file .env.network -f compose.self-hosted.yml exec backend python manage.py measure_reliability --answers research --users 1 2
```

Ubuntu staging server:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec backend python manage.py measure_reliability --answers research --users 1 2
```

## The demo

In **AI Assistant**, choose **Standard RAG** as the mode, **Ollama** as the provider and **Research (compares documents)** as the retrieval profile.

| Time | Do this | What the reviewer should see |
|---|---|---|
| 0:00 | Ask `Where do I get rid of an old pump?` | A question in other words than the document: "Used pumps can be handed in at the yard gate, free of charge." with its source. This needs `RAG_RESEARCH_COMPACT=1` and one more model ([how](ADVANCED-AI-ENGINEERING.md#the-compact-route-an-experiment)). Without it, a refusal appears |
| 0:25 | Ask in Japanese: `HP-200のメーカーは何時間以内に修理依頼に対応しますか？` ("Within how many hours does the maker of the HP-200 answer repair requests?") | Two sentences from two English files: Tanaka Industrial makes the pump, and Tanaka Industrial answers within 6 hours. Open **Sources**: **Found through** names the link |
| 1:00 | Ask `When does the service counter close?` | No choice is made between two equal documents: 17:30 and 18:00 are both shown, each with its source, under "Your documents disagree" |
| 1:25 | Ask `How heavy is the harbour pump HP-200?` | A refusal: the documents give its price, pressure and warranty, but no weight. 8 bar is not offered as an answer |
| 1:45 | Sign in as `bob` in a private window and ask `When does the service counter close?` | Nothing is found: Alice's documents do not exist for Bob. The server answers the same for her document's address, which `core.owner_isolation_test` checks for every route |
| 2:10 | As `alice`, delete `returns.txt`, then open the first conversation again | The answer is hidden, because the document it quotes is gone |
| 2:35 | Start a long question in **Research** in a second window, and ask in **Standard** at the same time. Then show [Memory on the staging server](MEASURED-RELIABILITY.md#memory-on-the-staging-server) | Both are answered, one after the other. In 3.5 GB, 144 of 144 answers were completed |

### If there is more time

- Ask `What is the pressure of the boiler BX-46?`, open **Sources**, then **Show in document**: 13 bar, and the scanned page with the row outlined in red.
- Set the framework to **LangGraph** and the mode to **Advanced Agent · Experimental**, choose the execution mode **Research**, start a question and kill the worker (below). The run continues after the restart, and finished steps are not repeated.
- End a person's access with `network.ps1 -Mode RemoveRole -User alice`, or the two commands for Ubuntu in [Roles and access](operations/ACCESS-ROLES.md#end-someones-access), then ask anything.

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml kill -s SIGKILL celery-worker
```

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml up -d celery-worker
```

On Windows, use `--env-file .env.network -f compose.self-hosted.yml` instead.

## Start over

Only the two demo people are touched. As `alice`, delete the demo documents under **Knowledge Library** and the conversations under **AI Assistant**, then upload the files again. To remove everything of both people, disable or delete `alice` and `bob` at `https://<address>/auth/admin/` after deleting their documents in the app. Do not remove Docker volumes: they hold everybody's data.

## If something fails during the interview

1. **Before the day**, record the seven steps once with the screen recorder of your computer (Windows: `Win`+`Alt`+`R`), at 1080p, without a sign-in or a password in the picture. Keep the file on the laptop, not only online.
2. Take one screenshot per step as a second fallback.
3. If an answer takes longer than 20 seconds, say that the model is being loaded and go on with the measured table; come back to it.
4. If the stack does not start, show the recording and say so. Do not present it as live.

Each expected answer in the table was produced by the real models with `RAG_RESEARCH_COMPACT=1`. The end-to-end script repeats the reworded question, the linked answer, the refusal, the isolation between people and the deletion:

```bash
python3 scripts/operations/end_to_end.py --url https://<address> --disposable -- docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml
```

It is for a disposable stack only: it stops services and kills the worker.

## Say these limits before being asked

- The questions are synthetic and written by the same AI agent as the code. No person has reviewed the answers.
- On two sealed sets, 256 answerable questions together, the compact route answered 68% correctly, the evidence route 75%, the shipped version 49%, and the goal was 80%. Both routes are off by default because they missed it. Details: [Measured reliability](MEASURED-RELIABILITY.md).
- One local model judges the evidence for everyone, so four people at once can wait about 11 seconds, or 5 to 6 with the compact route. A written answer in Standard takes about 12 seconds for one person on the small server profile with short documents, and over a minute with long ones.
- Research answers facts by quoting. It does not summarise well with a small local model.
- Charts and photos are not interpreted, only text and ruled tables.

## Failure recovery on the command line

These tests make failures happen on purpose. Run from `backend` with the test database:

```bash
python manage.py test connectors.connectors_test knowledge.route_reliability_integration_test chat.research_execution_test --noinput
```

They cover a worker that dies in the middle of a sync, a busy server, an unmounted folder, a revoked token, a provider outage and a queue backlog.
