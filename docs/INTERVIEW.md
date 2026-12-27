# Interview notes

For the [three-minute demo](DEMO.md). Every number here is measured and has its source in [Measured reliability](MEASURED-RELIABILITY.md).

## The architecture in 60 seconds

> RAG Workspace answers questions about a person's own documents, with local models only. The browser signs in through Keycloak and talks to a Django API behind one HTTPS gateway. Documents are cut into passages, embedded once and stored in PostgreSQL with pgvector, each row owned by one person.
>
> There are two ways to answer. Standard searches and lets a small language model write. Research is stricter: code splits passages into single statements, follows names from one document to the next, and removes statements with the wrong unit, date or thing. A small model then gives only a probability that a chain answers the question. It never writes what the person reads; the answer is copied from the sources, or it is a refusal.
>
> Slow work goes to a Celery worker. Its state is in PostgreSQL with leases, so when a worker dies another one continues, and no model call is paid for twice. All model calls share one fair queue, because everything has to fit on a server with four processors and eight gigabytes.

## Five questions

**How do you know the answers are good?**
Question sets are sealed before the code changes, with gates written down first. Each version answers a set once, all answers are saved, then all are scored together. On the last two sets shipped Research got 125 of 256 answerable questions right, the best experiment 192. It refused 61 of 64 correctly, the shipped version all 64. I missed my own gate of 80%, so the experiments are off.

**Why does it fail when it fails?**
Mostly by refusing. The right statement is usually found, and a model with 1.5 billion parameters does not see that "phone-free area" answers "Can I ring my mum here?". About 40 variants of prompts, languages, second looks and extra signals moved the result by less than the noise. That told me to stop tuning: the next step is a different kind of model, a small cross-encoder, for which the code already has a place.

**What did the memory limit teach you?**
That model file sizes say little. The shipped setup looked as if it fitted in 3.5 GB. In one test it failed in 4 of 6 fresh starts, because the embedding model grows while it indexes; on the whole stack it passed 6 of 6 with 170 MB to spare. Reading that model from its file gives a real margin without changing an answer. I also measured what did not work: keeping all models that way made answers take up to 28 seconds.

**How do you keep people's data apart?**
The owner comes from the verified token, never from the request, and is part of every query before ranking, of every cache key and of every background run. Administrators get 404 too. One test walks through every registered route as another person and as an administrator, and a route nobody listed makes it fail. Access is checked again before an answer is saved, so a role taken away in the middle ends the answer.

**What happens under load or when things break?**
One model serves everybody, so requests wait in one queue in order, two per person at a time. A full queue or a missing model is shown as an error, never as "not in your documents". An end-to-end run on the real stack kills the worker, stops the model server, fills the queue and closes the browser in the middle of an answer, then checks that nothing is stuck, doubled or half saved.

## One trade-off, measured

| | Correct, of 256 | Memory for models, with Standard | Four people at once in Research, slowest 5% |
|---|---:|---:|---:|
| Two embedding models | 192 | 5.9 GB | 8.2 / 6.9 s |
| One embedding model | 175 | 3.4 GB | 6.4 / 5.1 s |

17 more right answers cost 2.5 GB and about two seconds. On a server with 8 GB that is not a choice, so I built the smaller one, and then did not release it either because it missed its quality gate.

## Say this before being asked

- I built this with an AI agent, which also wrote the test questions. They are not independent, and no person has reviewed the answers yet. Blind review sheets are ready.
- It never ran on a real 8 GB server or for real users. The closest test limited the whole stack to 7.4 GB on a computer with 16.
- It is a demo and a development platform, not a production service.
