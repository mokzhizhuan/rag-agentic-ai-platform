# Phase 16.6 - Approved grounded artifact integration

## Candidate scope
Schema 5 adds one final artifact export to an approved sequential workflow. It
supports zero to three existing read-only governed tools, one synthesis, optional
evaluation, and a total of at most eight steps. Existing schemas 1-4 are retained.
Synthesis uses local Ollama through Custom Python, LangChain, LlamaIndex or LangGraph.
The export itself does not call a model, execute code, or contact a provider.

## Formats and bounded content
Text, Markdown, JSON, CSV, Word, Excel, PowerPoint and PDF are available.
Each export is a snapshot of validated question, answer, citations, provenance,
evaluation and separately identified tool results. The source is limited to 48 KiB
of UTF-8 JSON; output is limited to 1 MiB. PDF uses a paginated monospace JSON report
with non-ASCII characters represented by JSON escapes. PowerPoint is a bounded
plain-text data deck (maximum 80 slides), not a model-designed presentation.
CSV neutralizes formula-like cell starts; Excel cells are explicitly strings.
Markdown embeds the snapshot in an indented code block. Office archives undergo
bounded structural and round-trip checks. Code, HTML, ZIP, image and video exports
are not enabled in schema 5. Existing independent artifact APIs remain available.

## Queue and persistence
Migration 0004 adds WorkflowArtifact, a one-to-one run/job relation with private,
bounded binary data, source digest, byte count and SHA-256. A GenerationJob with
an internal provider marker is submitted atomically with the relation. The
workflow yields its Celery tick and is skipped while that job is active. The
existing generation queue renders it on a subsequent tick. A later workflow tick
validates and publishes the result. No nested Celery waiting or second worker.
Workflow exports intentionally do not enter legacy GeneratedArtifact storage:
legacy downloads do not recheck the source workflow's authorization. Internal
jobs are excluded from the legacy job listing, detail, cancellation and cleanup
endpoints. Ordinary legacy jobs retain their behavior.

## Authorization and lifecycle
The enterprise-approval-binding-v4 target includes exact export format, step and
references as well as the existing synthesis/tool configuration. The worker
checks explicit scope, workflow identity, evidence, approval, deadlines, tools,
grounding and job identity before rendering and again before publication.
Authenticated GET /api/workflows/runs/<uuid>/artifact/ serves only completed,
currently authorized, integrity-verified bytes as an attachment. Completed run
metadata is withheld on revocation or integrity failure. No artifact is produced
for abstention. Pending jobs cancel with their workflow; a result rendered before
cancellation but not published is withheld and cleared. Unknown or interrupted
jobs fail closed and are not replayed. Terminal run deletion removes only its
own bound job and export row. Rendering holds transactional locks for a bounded
operation; hard interruption during rendering is not promised.

## Acceptance status
This file describes the candidate, not an assertion of runtime acceptance.
The consolidated package includes 19 new offline tests and 18 PostgreSQL
integration test methods, a local live acceptance script (20 scenarios, 49
security groups), and regression registration for schema 4 and 5. Exact results
must be obtained from the target environment. The schema 4 registration fix is
included in this candidate, since the preceding Phase 16.5 full regression did
not include its new tests. This does not retroactively change that prior report.

## Limitations and release boundaries
- Hashes bind application state; they are not signatures against a privileged DB writer.
- Previously downloaded copies cannot be recalled on document revocation.
- Existing six historical GeneratedArtifact files are not migrated or redesigned.
- Internal export bytes increase PostgreSQL backup size; full off-device restore
  and broad production storage/resource review remain later release requirements.
- Format rendering is deterministic, not semantic content generation or visual QA.
- Browser/Keycloak end-to-end workflow UI integration is deferred to Phase 16.9.
- Langflow enterprise execution remains disabled. No paid AI calls are introduced.
- Production acceptance and hosted CI are separate from this local checkpoint.
