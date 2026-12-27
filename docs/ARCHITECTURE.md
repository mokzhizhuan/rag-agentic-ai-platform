# Architecture

Three paths matter: how a document becomes searchable, how an answer is made, and how background work survives a crash. The routes and payloads are in [Architecture and API](ARCHITECTURE-AND-API.md).

| | State |
|---|---|
| Standard chat, Research with rules and `llama3.2` as judge, background runs, roles | Ships, on |
| Online providers, connected sources, tools for other programs | Ships, needs a setting |
| [Evidence route and compact route](ADVANCED-AI-ENGINEERING.md#the-evidence-route-an-experiment), `RAG_RESEARCH_REWORDED` | Experimental, off, on hold |

## From a file to searchable passages

```mermaid
flowchart TD
  A["Upload"] --> B{"Role, limits,<br/>file really is its type?"}
  B -->|no| X["Refused, nothing stored"]
  B -->|yes| C["Same file already there?"]
  C -->|yes| Y["Not stored twice (409)"]
  C -->|no| D["Row: processing<br/>File in private storage"]
  D --> E["Read text, tables, scanned pages"]
  E --> F["Cut into passages.<br/>A table row stays whole"]
  F --> G["Embed with one local model"]
  G --> H[("Passages and vectors,<br/>one owner")]
  H --> I["Row: ready"]
  E -->|cannot be read| Z["Row: failed, with the reason"]
  G -->|model away| Z
```

- Only `ready` documents are searched, always filtered by owner, embedding model and size in SQL before anything is ranked.
- Code: upload and checks in [`knowledge/views.py`](../backend/knowledge/views.py), reading in [`knowledge/ingest.py`](../backend/knowledge/ingest.py) and [`knowledge/document_layout.py`](../backend/knowledge/document_layout.py), vectors in [`knowledge/embeddings.py`](../backend/knowledge/embeddings.py), rows in [`knowledge/models.py`](../backend/knowledge/models.py).

## From a question to an answer

```mermaid
flowchart TD
  Q["Question"] --> R{"Signature, role,<br/>two at once per person"}
  R --> M{"Mode"}
  M -->|Standard| S1["Search by meaning and by words"]
  S1 --> S2["llama3.2 writes the answer,<br/>shown while it is written"]
  M -->|Research| T1["Plan the parts of the question"]
  T1 --> T2["Search each part"]
  T2 --> T3["Split passages into statements,<br/>follow names across documents"]
  T3 --> T4{"Do rules account<br/>for every word?"}
  T4 -->|yes| T7
  T4 -->|no| T5["Code removes chains with a wrong unit,<br/>date, day or thing"]
  T5 --> T6{"A small model says only<br/>how likely each chain answers"}
  T6 -->|likely enough| T7["Copy the statements, number the sources,<br/>show versions and disagreements"]
  T6 -->|not enough| T8["Refuse, and say what is missing"]
  T6 -->|no reply| T9["Error: could not be checked.<br/>Never counted as a refusal"]
  S2 --> V{"Access still valid?"}
  T7 --> V
  T8 --> V
  V -->|yes| W["Save question and answer together"]
  V -->|no| N["Stop, save nothing"]
```

- **In Research a model never writes text a person sees.** It returns one probability per chain, so it cannot invent a fact. It can still pick the wrong one.
- All calls to the local models share one queue in PostgreSQL, first come, first served, across web and worker processes. The compact route takes one turn per question.
- Opening an old answer checks its sources again. When a quoted document is gone, the quote is gone too.
- Code: the stream in [`chat/views.py`](../backend/chat/views.py), Research in [`knowledge/research_chat.py`](../backend/knowledge/research_chat.py) and [`knowledge/adaptive_agent.py`](../backend/knowledge/adaptive_agent.py), statements and chains in [`knowledge/answer_planner.py`](../backend/knowledge/answer_planner.py), choosing in [`knowledge/evidence_reader.py`](../backend/knowledge/evidence_reader.py) and [`knowledge/evidence_routing.py`](../backend/knowledge/evidence_routing.py), the queue in [`core/ai_resources.py`](../backend/core/ai_resources.py), old answers in [`knowledge/answer_access.py`](../backend/knowledge/answer_access.py).

## Background work and recovery

```mermaid
sequenceDiagram
  participant P as Person
  participant A as API
  participant D as PostgreSQL
  participant W as Worker
  participant N as Next worker
  P->>A: Start, with a request ID
  A->>D: One row per person and ID
  Note over A,D: The same ID again returns the same run
  W->>D: Claim the run, new lease
  loop Each search and judgement
    W->>D: Save progress and the reserved model call
  end
  Note over W: The worker is killed
  N->>D: Claim the same run, newer lease
  N->>D: Read the passages again with today's access
  Note over N: Judged chains are kept.<br/>A call that may have run is not repeated
  N->>D: Finish, if the role is still valid
  W--xD: The old lease can no longer write
```

- When search or a model is away, the run waits 30 seconds, 2 minutes, then 10 minutes, and then finishes with what the rules find.
- Every model call is reserved before it is sent and settled once. A call whose fate is unknown counts against the budget and is never sent again.
- Code: the queue in [`chat/durable_execution.py`](../backend/chat/durable_execution.py), Research runs in [`chat/research_execution.py`](../backend/chat/research_execution.py), reservations in [`knowledge/model_router.py`](../backend/knowledge/model_router.py), roles in [`core/access.py`](../backend/core/access.py).
