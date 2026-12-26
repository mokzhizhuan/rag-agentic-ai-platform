# Three-minute demo

Shows a multilingual question over two documents, the evidence behind the answer, a refusal, a recovery and measured results. Everything runs on one computer with local models. The documents are invented.

## Before the interview (about 5 minutes)

1. Start the workspace: [network setup](operations/SELF-HOSTED-NETWORK.md) on Windows, or the [staging server](operations/STAGING-SERVER.md) on Ubuntu.
2. Sign in as a test person and upload the five files in [`docs/demo`](demo) under **Knowledge base**. Wait until all five are ready.
3. Store the measurement that the last step shows. Windows PowerShell (about 3 minutes, without answers):

```powershell
docker compose --env-file .env.network -f compose.self-hosted.yml exec backend python manage.py measure_reliability
```

Ubuntu staging server:

```bash
docker compose --env-file .env.staging -f compose.self-hosted.yml -f compose.staging.yml exec backend python manage.py measure_reliability
```

4. Ask one question first so the model is loaded. Without a graphics card a research answer takes 20–40 seconds, so talk while it runs.

## The demo

In **AI Assistant**, choose documents (RAG) as the mode, **Ollama** as the provider and **Research (compares documents)** as the search method.

| Time | Do this | What the reviewer should see |
|---|---|---|
| 0:00 | Ask `What is the maximum pressure of the HP-200 and its warranty period?` | 8 bar from `safety-zh.txt` (Chinese) and 24 months from `warranty-ja.txt` (Japanese), each with its source. No document holds both facts |
| 0:40 | Open **Sources** | The exact passage behind each statement. Only quoted, checked statements appear |
| 1:00 | Ask `What is the price of the Harbour pump HP-200?` | Both prices, SGD 1,250 and SGD 1,400, marked as disagreeing. The system does not pick one silently |
| 1:20 | Ask `What is the delivery time of the HP-200?` | It says that the documents do not answer this |
| 1:45 | Open the durable agent, choose **Research (compares documents)**, start a run, cancel it, then choose **Continue run** | The run stops within seconds and continues with the work it already finished |
| 2:20 | Open the dashboard and select the cancelled runs | Cancelled work is counted apart from errors, and leads to the run itself |
| 2:40 | Open **Benchmarks**, then **Measured reliability**, and select a method | Results by language and kind of question, with the checks that passed or failed |

Fixture IDs for deeper questions: the 48 measured questions are `en-01` to `en-12`, and the same for `zh`, `ja` and `ko`, in `backend/knowledge/reliability_cases.py`.

## Measured before and after

See [Measured reliability](MEASURED-RELIABILITY.md). Say these limits before being asked: the questions are synthetic and written by the developer, no person has reviewed the answers yet, and the ranking was adjusted after seeing these questions.

## Failure recovery on the command line

These tests make failures happen on purpose. Run from `backend` with the test database:

```bash
python manage.py test knowledge.route_reliability_integration_test chat.research_execution_test enterprise_workflows.tool_requests_test --noinput
```

They cover a provider outage, a provider that stops partway, a worker that dies, repeated requests, a queue backlog, a deadline and a tool reply that is lost.
