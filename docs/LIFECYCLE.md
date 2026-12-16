# Phase 16.7 - Unified lifecycle monitoring

Owner-scoped GET-only endpoints under `/api/lifecycle/`: capabilities, summary,
activities, activities/{kind}/{id}, activities/{kind}/{id}/timeline, diagnostics.
Six kinds: workflow, generation, agent, quality, approval, ingestion. Approvals
are scoped through their parent run. Export relationships require both owners.
No execution mutation, external tracing, model calls, new worker or migration.

List/summary/diagnostics accept kind, status, from and to (aware ISO timestamps;
creation time, inclusive lower/exclusive upper). Default 30 days, max 366 days.
Activities additionally accepts limit (1–50), offset (0–500). Reuse returned
from_at/to_at for paging; concurrent changes can shift offset pages. Each kind
reads at most offset+limit+1 rows. Summary uses database grouped counts; diagnostics
samples at most 100 recent records per kind and marks truncation. Counts are
records, not unique executions; linked jobs and approvals count separately.

Only explicit safe metadata is emitted. Unknown statuses become unknown, raw
errors and content are not returned. Generation timestamps support queue and
execution duration; other runs have elapsed wall duration only when recorded.
Knowledge ingestion lacks finish time. Approval deadline passed is not a state
transition. Timelines are partial; workflow and agent events are limited to 32,
with allowlisted event names; existing historical logs remain authoritative.
No CPU/RAM per execution is inferred. No global administrator access, no frontend
changes, no real browser JWT acceptance in this candidate. Existing standalone
observability and evaluation routes unchanged. Full integration and hosted CI
remain mandatory before release. No database backup is required for this source-only
change; prior encrypted backup retention and credential rotation remain separate.
