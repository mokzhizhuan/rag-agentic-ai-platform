# Phase 11.10 — Durable agent evaluation and observability

Baseline: `209189d3853c97d59f97d0f787d944409b3ca336`.

## Architecture and scope

No database schema changes or new services. Existing `AgentRun`, `AgentEvent`, and `AgentApproval` are authoritative. Existing RAGAS experiments, `Execution` records, cloud-export allowlists, and LangSmith/Langfuse quotas are unchanged. Streaming Advanced Agent continues to use its existing execution metadata; the new detailed timing and fixture evaluation concern **durable** runs only.

- `agent_timing.py`: monotonic duration of a node or actual tool callable invocation. A dispatch marker distinguishes actual callable invocation from planning or a tool reservation. This is not proof that a remote subprocess actually performed an operation.
- `chat/durable_execution.py`, `chat/multi_execution.py`: append measurements to existing settled-node events. No extra model/tool calls or DB writes per node; tool callable is wrapped in memory. Multi-Agent preparation is recorded separately on the pending approval event. Work lost during an interrupted node or failed preparation may not have a settled timing record.
- `agent_metrics.py`: explicit numeric/enum allowlist for projections, aggregation, and historical compatibility.
- `agent_views.py`: authenticated owner-scoped GET endpoints. The latest 50 saved runs, with per-run caps of 100 events and 10 approvals (one extra row detects truncation). Django 5.2 sliced prefetch limits children per parent, not globally. Responses are no-store. The observation window is bounded and is not a lifetime metric or transactional snapshot of active runs.
- `agent_evaluation.py`: versioned, deterministic fixture checks over the latest exact matching saved Multi-Agent run per case. No model calls, new execution, upload, or RAGAS overwrite.
- `AgentMetricsPanel.tsx` and `AgentEvaluationPanel.tsx`: optional on-demand panels on the existing Observability and Evaluation pages. Existing UI remains available. Neither panel exports new metrics to cloud providers.

## API contracts

`GET /api/observability/agents/`: `{schema, limit, summary, runs}`. A run includes its UUID, mode, policy, status, allowlisted error, creation time, wall duration if terminal, safe ordered lifecycle events and node/tool projections, approval status/timing, recorded counters, and last successful structured coverage. `trace_complete` means the bounded recorded sequence is contiguous and includes the terminal event, not that all work was observed or that a security proof exists. No raw objective, answer, filename, document ID, chunk contents, approval ID, arguments, checkpoint, owner subject, or arbitrary error strings are returned.

`GET /api/observability/agent-evaluation/`: `{dataset, limit, sample_size, cases, passed, failed, scored, pass_rate}`. Only fixed public synthetic fixture instructions, expected values, Boolean check results, status, and the matching owner-scoped run UUID are returned. Actual saved answers and sources are read internally only for scoring. Both APIs reject query parameters and write methods; identity comes from authenticated `request.user`.

## Metric semantics

- Completion rate = completed / (completed + failed + cancelled + interrupted), not answer correctness. Active runs excluded from denominator.
- Wall time includes queueing, human wait, worker overhead and execution. Do not subtract approval wait and call the remainder exact execution time.
- Node duration and dispatch duration are monotonic measured samples; dispatch is a subset of a node, not additive. Manual preparation is separate. Historical missing duration remains null, displayed as an em dash. A duration of zero is a valid measured value.
- Tool outcomes = recorded tool node outcomes; explicit non-dispatch events excluded. Legacy records without a dispatch marker are counted separately. A reserved call, lost event, or pre-dispatch failure is not counted as a measured invocation. A successful callable that later fails node validation can be recorded as an error outcome. Existing MCP transport metadata is preserved; unmarked transport is not inferred to be native.
- Human decision duration includes approved/consumed/rejected records with a valid decision timestamp; cancelled/expired records are not treated as human decisions. Resume duration measures decision to consumption, not end-to-end execution. Pending decisions have no completed wait sample.
- Coverage is weighted over the last successful retrieval of each completed, nontruncated, contiguous structured run. Conflicts count as not covered. Repeated retrieval events are not summed. This is explicit-field coverage, not semantic recall or faithfulness.
- Model-call counters are highest observed reservations per run, not exact provider token usage. Missing or interrupted work may be absent. Security-denial counts are recorded durable events only, not all rejected HTTP requests. Ordinary human rejection is not a security incident.

## Fixture dataset `agent-fixtures-v1`

All cases require Durable Multi-Agent mode. Latest exact matching objective (including punctuation) and approval policy in the latest 50 runs is selected. Incomplete/active/truncated matches are unscored; missing matches are `not_observed`. A newer failure is never replaced by an older success. Pass rate uses scored cases only; report sample size and coverage separately. A fixture run can be scored again after normal user-driven execution; evaluation itself never executes or mutates runs.

| Case | Policy | Expected |
|---|---|---|
| arithmetic | automatic | `Calculate 25 * 12.` → 300, one successful calculator, zero observed model calls |
| manual-approve | manual | `Calculate 45 * 12.` → 540, consumed calculator approval |
| manual-reject | manual | `Calculate 55 * 12.` → reject, no dispatch, no published result |
| atlas-facts | automatic | `Search my knowledge base for Project Atlas's database, authentication service and equipment unit price.` → PostgreSQL, Keycloak, SGD 120, valid citation indices, 3/3 coverage |
| atlas-manual | manual | same Atlas objective → approval for each recorded successful search |
| missing-evidence | automatic | `Search my knowledge base for Project Unknown987's database.` → explicit abstention, two successful searches, zero coverage |
| refinement-reject | manual | same Unknown987 objective → approve first search, reject second, no published result |

Atlas/Unknown987 expectations assume the synthetic fixture data from earlier phases is unchanged. Do not treat a changed knowledge base as a security failure. Citation check confirms expected structured facts and in-range source indices with valid source identity shape, not semantic entailment or present-day ownership. Approval checks compare recorded tool sequences and final approval records, not cryptographic evidence of ordering or complete audit coverage. Scores measure these specific fixtures and should never be presented as a general agent accuracy benchmark.

## Privacy and performance boundaries

No new cloud telemetry, no automatic polling on the new panels, and no duplicate event table. Historical rows are not backfilled. Deleting a saved durable run deletes its events/approvals; it disappears from these dashboards; existing anonymized-style Execution metadata has its previous retention semantics. No migration or extra paid API. The owner-filtered read path is bounded but still incurs three SELECTs for a nonempty snapshot; full PostgreSQL validation is part of the deployment checklist. Existing streaming trace data and general RAGAS workflows are unchanged. This is local observability, not an independently certified security audit or production-grade APM system.
