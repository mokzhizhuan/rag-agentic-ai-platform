# Three-minute demo

Shows an answer linked across two documents and two languages, a value read from a scanned table, a refusal, a denied access, a background run that survives a killed worker, and measured results. Everything runs on one computer with local models. The documents are invented.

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
| 0:00 | Ask in Japanese: `HP-200のメーカーは何時間以内に修理依頼に対応しますか？` ("Within how many hours does the maker of the HP-200 answer repair requests?") | Two sentences from two English files: Tanaka Industrial makes the pump, and Tanaka Industrial answers within 6 hours. Open **Sources**: **Found through** names the link |
| 0:35 | Ask `What is the pressure of the boiler BX-46?`, open **Sources**, then **Show in document** | 13 bar, the table row with its column names, and the scanned page with the row outlined in red |
| 0:55 | Ask `How many people work for the maker of the HP-200?` | A refusal: "One step is documented, but the document that completes it is missing." Nothing is guessed |
| 1:10 | Open `/evaluation` in the address bar | The dashboard opens instead, and the page is not in the menu. Hiding it is only a convenience: the server answers 403 as well, which `core.access_enforcement_test` checks for every route |
| 1:25 | Set the framework to **LangGraph** and the mode to **Advanced Agent · Experimental**. Below, choose the execution mode **Research**, start `How long is the warranty on products from the maker of the HP-200?`, and stop the worker at once (below). Start it again | The run stays **running**, then **Continued after an interruption** appears and it completes. Finished steps are not repeated |
| 2:15 | End the person's access (below), then ask anything | "Your account does not have the role …" or a request to sign in again. An administrator cannot open the documents either |
| 2:35 | Sign in as `bob`, open **Benchmarks**, then **Measured reliability** | Results by language and kind of question, wrong answers, time per step, several people at once, and which question sets were used while building |

Stop the worker, then start it again. If the run finished first, start another one.

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml kill -s SIGKILL celery-worker
```

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml up -d celery-worker
```

On Windows, use `--env-file .env.network -f compose.self-hosted.yml` instead. End access with `network.ps1 -Mode RemoveRole -User alice`, or the two commands for Ubuntu in [Roles and access](operations/ACCESS-ROLES.md#end-someones-access).

## Say these limits before being asked

- The questions are synthetic and written by the same AI agent as the code. No person has reviewed the answers.
- On 120 sealed questions, Research answered 75% correctly and the goal was 80%. It gave no wrong answer but refused 24 questions it could have answered. Reworded questions are weakest. Details: [Measured reliability](MEASURED-RELIABILITY.md).
- One local model judges the evidence for everyone, so four people at once can wait up to 20 seconds.
- Research answers facts by quoting. It does not summarise well with a small local model.
- Charts and photos are not interpreted, only text and ruled tables.

## Failure recovery on the command line

These tests make failures happen on purpose. Run from `backend` with the test database:

```bash
python manage.py test connectors.connectors_test knowledge.route_reliability_integration_test chat.research_execution_test --noinput
```

They cover a worker that dies in the middle of a sync, a busy server, an unmounted folder, a revoked token, a provider outage and a queue backlog.
