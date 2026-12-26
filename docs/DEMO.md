# Three-minute demo

Shows a reworded question, an answer built from two documents, a value read from a scanned table, a refusal, a permission that is taken away, and measured results. Everything runs on one computer with local models. The documents are invented.

## Before the interview (about 5 minutes)

1. In `.env.network` (Windows) or `.env.staging` (Ubuntu), allow the demo folder. Use your own path:

```
RAG_SOURCE_FOLDER=D:/Github/rag-agentic-ai-platform/docs/demo/handbook
RAG_SOURCES='[{"id":"handbook","name":"Staff handbook","kind":"folder","path":"/srv/source","allow":["rag-user"]}]'
```

2. Start the workspace: [network setup](operations/SELF-HOSTED-NETWORK.md) on Windows, or the [staging server](operations/STAGING-SERVER.md) on Ubuntu.
3. Sign in as a test person with the role `rag-user`. Under **Knowledge Library**, upload the five text files and `boiler-readings.png` from [`docs/demo`](demo), and wait until all are ready.
4. In **Connected sources**, choose **Connect: Staff handbook**, then **Choose files**, `travel.txt`, **Save and sync**.
5. Store the measurement that the last step shows. Windows PowerShell (about 3 minutes):

```powershell
docker compose --env-file .env.network -f compose.self-hosted.yml exec backend python manage.py measure_reliability --answers research --users 1 2 4
```

Ubuntu staging server:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec backend python manage.py measure_reliability --answers research --users 1 2 4
```

## The demo

In **AI Assistant**, choose **Standard RAG** as the mode, **Ollama** as the provider and **Research (compares documents)** as the retrieval profile.

| Time | Do this | What the reviewer should see |
|---|---|---|
| 0:00 | Ask `How much would I have to pay for the Harbour pump HP-200?` | Both prices, SGD 1,250 and SGD 1,400, with a note that the documents disagree. The question never says "price" |
| 0:30 | Ask `How quickly does the maker of the HP-200 answer service requests?` | Two sentences from two files: Tanaka Industrial makes the pump, and Tanaka Industrial answers within 6 hours. Open **Sources**: **Found through** names the link |
| 1:00 | Ask `What is the pressure of the boiler BX-46?`, open **Sources**, then **Show in document** | 13 bar, the table row with its column names, and the scanned page with the row outlined in red |
| 1:20 | Ask `What is the pressure of the boiler BX-45?` | A refusal: the scanned digit could not be read reliably. This is deliberate |
| 1:35 | Ask `What is the delivery time of the HP-200?` | "Your documents mention it, but do not state this." |
| 1:50 | Ask `What is the travel allowance?`. Then remove the role `rag-user` from the person in Keycloak, sign in again, and ask once more | First SGD 95 per day. Afterwards nothing: the copy is hidden from search, answers and previews |
| 2:30 | Open **Benchmarks**, then **Measured reliability** | Results by language and kind of question, time per step, one to four people at once, and which question sets were used while building |

If changing the role takes too long in the room, set `"allow":[]` beforehand on a second computer, or show the test instead: `python manage.py test connectors.connectors_test.AccessTests --noinput`.

## Say these limits before being asked

- The questions are synthetic and written by the same AI agent as the code. No person has reviewed the answers.
- The first sealed test gave 60%. The faults it showed were fixed, and a second sealed set was measured once. Both numbers are in [Measured reliability](MEASURED-RELIABILITY.md).
- Research answers facts by quoting. It does not summarise well with a small local model.
- Charts and photos are not interpreted, only text and ruled tables.

## Failure recovery on the command line

These tests make failures happen on purpose. Run from `backend` with the test database:

```bash
python manage.py test connectors.connectors_test knowledge.route_reliability_integration_test chat.research_execution_test --noinput
```

They cover a worker that dies in the middle of a sync, a busy server, an unmounted folder, a revoked token, a provider outage and a queue backlog.
