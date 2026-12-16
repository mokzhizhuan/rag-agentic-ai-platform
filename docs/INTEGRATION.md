# Phase 16.11 integration acceptance

Baseline: 85f5076ae6fd79677a03bc23aea3b667ffc34fb0 (2,030 regression executions).

Four cross-surface tests and one release registration test are added to offline CI. Expected full local count: 2,035. Explicit live test module is excluded from offline registration: four native and one conditional Langflow tests, each with two actual ingested synthetic owners and a foreign-scope denial. No paid provider is selected. Literal model results and extractive fallback are reported separately; both require generation performed, authorized evidence and expected answer. An abstention is not a pass. Test DB is disposable test_ragdb, guarded against pre-existing DB; never run tests against ragdb or reuse test databases. Langflow external configuration is operator-attested, not guaranteed by the backend. Review configured flow and disable remote providers/tracing before running it. Langflow may persist synthetic session logs outside the test DB.

Offline tests use signed JWT with mocked JWKS, actual SQL, existing deterministic workflow rendering and synthetic quality capture. They do not prove actual Keycloak login or production Celery execution. Live test exercises the unified benchmark-backed execution service, not every chat route or worker. Running-worker, authenticated HTTP, actual quality evaluation, browser polling and resource checks require separate operator evidence (see package README). No application records are created automatically by live suite; test database lifecycle is managed by Django. Manual tests must use disposable test owners, synthetic data, explicit Ollama selection and no external tracing; do not upload secrets or raw HAR files. Do not delete existing records or volumes. Hosted CI, protected backup, formal accessibility, production security and off-device restoration are not established by this phase. No migration or dependency change.

## Consolidated document completion correction (16.11M)

Report generation opts in to strict provider termination and bounded per-call output budgets. Short Markdown/TXT requests bypass outline generation; detailed TXT reports use bounded sections. Explicit recognized numeric length limits fail closed when not met. Short Word/PDF requests use the existing report renderers and may fail their minimum-body check; explicit table requests retain the existing report/table path. Long reports retry incomplete sections at most three times. No global model setting changes, downloads, parallel calls or new dependencies. Completion metadata and prose-tail checks are not factual validation. Source-only prompting is not a guarantee against hallucination. Non-report generation behavior and late cancellation semantics remain unchanged. Sixteen offline regression scenarios are registered; actual local inference and operator acceptance are separate.

### 16.11N measured generation progress
Running job API exposes persisted milestones. Report sections occupy 15–90%; assembly 92%, save 97%, terminal success 100%. Progress callbacks are monotonic within each bound generation; no new polling. Browser acceptance must verify progress across refresh and retries. Percentages measure milestones, not token generation or elapsed time.

### 16.11O bounded refusal recovery
The 18/20 Cedar quality run identified two false refusals after actual inference. Native grounded capture now attempts existing literal fallback for a narrow single-source explicit field lookup only after the unchanged lexical evidence gate passes. Complete original chunk must be a recognized simple record or single direct statement; duplicates, other prose, missing facts, unsupported citations and multi-source ambiguity preserve refusal. This is a heuristic, not semantic truth or comprehensive injection detection. Native profile identities advance to v4; old results stay immutable and must not be used as comparable baselines. Langflow, standard chat, enterprise synthesis and quality gate unchanged. Eight additional provider-free tests are registered through existing suites. Fresh native and Langflow live acceptance and same immutable Cedar dataset (new job, no baseline) required; prior failure preserved.

Phase 16.11P: O recovered multiline fixtures but rejected the actual whitespace-flattened Cedar record. Native recovery now also accepts complete, explicitly labeled flattened project records using a bounded label vocabulary (Authentication Service, Database, Equipment Unit Price); unknown labels, duplicate fields, omitted context and unsafe/extra text fail closed. This is not a general-purpose field parser. Eleven additional tests use the observed ingestion format and negative controls, including the graph path. Native prompt/configuration profiles advance to v5; Langflow stays v3. No changes to ingestion, quality gate or prior evaluation history. Re-run the deterministic Cedar dataset with semantic disabled, no comparison baseline, preserving all earlier failures.

### 16.11Q enterprise workflow frontend
Schema-aware draft creation and read-only version display; four native engines, Ollama only, explicit scope for schemas 3–5, bounded tools, eight export formats. Approval targets, provenance and tool outputs are displayed separately. Owner-bound export bytes are downloaded using the existing refreshed authentication path and checked against metadata size and SHA-256 before saving. No backend changes, migrations or dependencies. Browser and actual export acceptance remain required; helper tests are not a browser test.

### 16.11Q document correction

Reject malformed or duplicate outline headings before section inference, retain explicit numbered outlines, enforce recognized word-count ranges and allocate bounded section budgets. Eight tests extend the existing document suite (28 tests expected). This correction changes document generation and validation only; no model, dependency or migration changes. Previous Q evidence is historical, not a new candidate pass. Fresh source-bound live checks and operator review are required. Job 31 failed safely at 92 percent with duplicate heading; do not delete failure history automatically. Lifecycle naming, UI contrast, sustained load and production hardening remain deferred. Word counts use whitespace-delimited title, headings and bodies, excluding Markdown heading markers. Live factual accuracy requires operator inspection.

## 16.11R — Consolidated artifact intelligence and usability

D01–D10 are addressed in a single source delta over the document-corrected Q
candidate. D11/D12 adaptive polling scheduling is unchanged. The operator
accepted practical responsiveness and hidden-tab suspension; exact periodic
idle frequency remains unverified and is not a measured performance benchmark.

- Explicit format selection wins; an optional explicit filename determines an
  auto-selected format by its extension. Recognized output suffixes and
  output-format phrases take precedence over topic keywords. Ambiguous requests
  default to Markdown. Filename/output mismatch fails before generation.
- Portable owner-facing filenames derive from a supplied name, a recognized
  filename in the prompt, an already-produced title, or a bounded prompt title.
  No extra model call. Generated bytes use a random private storage basename;
  rename changes metadata only, preserves extension and checks owner scope.
  Existing artifacts are not migrated or automatically renamed. Duplicate
  display names are checked best-effort; storage identifiers remain distinct.
- Public generation jobs display a request-derived title. Lifecycle exposes
  current owner-authored workflow name and version only for same-owner relations;
  no historical name snapshot or private prompt projection is introduced.
- Section length allocation is flexible within a fixed total word budget, with
  feedback on the previous attempt and compact rendering for bounded prose.
  Existing terminal/completion and strict document validation remain mandatory.
  Local Ollama may still fail to follow a requested structure; do not claim a
  semantic quality guarantee or silently save an incomplete document.
- UI exposes Plain Text, optional filename, rename, job titles and targeted
  readability adjustments. No new dependency, database migration, provider,
  storage migration or scheduler change.

R adds 12 document/naming tests (including four Django API tests) and two
lifecycle owner-scoping tests to existing registered suites. Expected document
suite 40, enterprise suite 299, full regression 2104 executions; selected
backend 184 including the complete 14-test lifecycle suite, frontend 37.
Counts are expected from the registered suite inventory, not yet a Docker pass.
Run the exact-source release checks, offline suites and actual local operator
checks before acceptance. No paid inference required. New source-bound live
checkpoints are required by the existing gate. Preserve Q evidence and logs.

### R naming refinement

The observed TXT filename copied generic format instructions into its stem.
The shared deterministic prompt title now strips leading format/type scaffolding,
extracts subject and useful purpose, and limits prompt-derived labels to six
words. Existing explicit filename validation, captured generated-title priority,
random storage keys and owner checks are unchanged. Job labels use the same
prompt fallback, not an extra model call; completed names may differ when a
generated document title is available. No historical files are automatically
renamed. This heuristic is not general semantic understanding. Ten naming
subcases and a generated-title cleanup assertion extend the existing test
method without changing suite counts. The isolated selected regression runner
sets RAG_PHASE13_QUOTAS=0 for that test process only, preserving the six-query
lifecycle assertion. The earlier R logs remain historical; new fingerprint
requires new source-bound acceptance evidence.

### R final content-aware naming refinement

User-facing automatic document filenames now use natural capitalization and
spaces; common source-file names use underscores, and TSX component names use
PascalCase-style naming while preserving established mixed-case names. Explicit
valid filenames still take precedence. Existing generated titles and bounded
content-derived names (Markdown headings, HTML titles, unambiguous Python public
symbols and named default TSX components) are preferred over prompt fallback.
Short prose generation may return an optional first-line ARTIFACT_TITLE field
in the existing inference response: the field is captured separately, removed
before word-count and completion validation, and recorded only for a valid
body. Missing or unusable titles fall back deterministically; repeated or
malformed title marker lines fail validation rather than leak into a document.
No additional provider invocation is introduced for naming; a small output
budget allowance applies only to short auto-named documents. Explicit filenames
provided in the form skip this metadata request. Other formats retain their
existing output grammar. This is not a guarantee of perfect semantic titles.

Completed generation jobs read the current artifact filename via a single
owner-scoped scalar subquery; queued/running/failed jobs retain a bounded
prompt-derived or explicit title. This preserves ownership isolation even if a
plain integer artifact pointer is invalid or points to another owner. No schema,
file storage path, artifact bytes, automatic historical rename, polling scheduler,
provider setting or runtime quota change is introduced. Historical completed jobs
may display the filename they already have, including legacy generic names.
The optional filename and rename controls remain. Existing strict Ollama report
limitations and pending browser/release acceptance remain documented.

The existing lifecycle six-query assertion now scopes its quota environment
exception to the measured GET in that test, preventing the known quota counter
SQL from confusing the independent lifecycle query budget in full regression.
The previous isolated selected-test runner override is preserved. This is a
regression-test-only change; quota enforcement remains enabled in live runtime.
New assertions extend existing test methods (selected backend 184, frontend 37,
full 2104 expected); fresh exact-source acceptance is required.


### R readable duplicate names

New owner-visible duplicates use `Report (2).txt`, `Report (3).txt` or
identifier-friendly source-file variants such as `salary_calculator_2.py`.
Existing filenames are checked case-insensitively within the authenticated
owner only. Numbering selects the first free variant, preserves the extension
and respects existing character and UTF-8 byte limits; exhaustion returns a
controlled conflict instead of generating a random visible suffix. PostgreSQL
transaction-scoped owner locks coordinate the generation and rename endpoints
without holding a lock during model inference. Other database backends retain
best-effort display-name allocation. Rename still rejects an occupied name
with 409. Storage remains opaque and unique, and historical files are not
renamed. Existing test methods cover numbered allocation, limits, owner scope,
case-insensitive collisions, and storage byte preservation. No schema change,
extra inference, frontend change, or additional test-method count.

## 16.11S image provider authorization

Image generation and reference-guided image editing require the explicitly
selected OpenAI provider. The generator rejects other providers before either
OpenAI image helper can run, and both synchronous and queued APIs validate the
resolved format, including automatic requests resolved to image. Explicit
OpenAI image requests remain supported. Ollama video generation from supplied
still images remains local and is not treated as image generation. Regression
tests mock image helpers and video rendering; they make no provider requests.
Two offline test methods extend the registered document-completion suite.
The current module has 48 tests: six follow-up document regressions plus the
two S tests beyond the older R inventory of 40. The revised full regression
inventory is 2,112 expected executions (2,104 previously recorded plus those
eight methods); the full aggregate was not run for S. No new dependency,
migration, paid fallback or unrelated provider behavior is introduced.

## 16.11T — Consolidated correctness hardening

Ten review findings were reproduced and resolved. Extractive recovery now
rejects placeholder values including TBD without changing model abstention or
valid concrete values such as Keycloak. Markdown structure checks respect
fence marker lengths and list/thematic-break context; compact tables count as
substantive only when their header, divider and data rows form a consistent
multi-column table. Explicit numeric separators still normalize duplicate
headings, while leading digits in descriptive headings remain significant in
outline planning and final validation.

Automatic format resolution now prioritizes an explicitly requested code
deliverable over a report mentioned as its purpose, while retaining report
selection when Python is only the subject. Both synchronous and queued API
paths are covered. Truncated report sections retain the existing bounded
768-token allowance; only completed over-budget drafts lower it, with the
existing three attempts and character/token caps. Short-report targets above
the 200-word bounded path route to section generation; direct short-path calls
reject them before inference. PDF table repair receives the remaining report
word budget and retries structurally valid drafts that exceed it. Interrupted
stream bodies become retryable completion errors only for strict artifact
calls; ordinary chat errors remain provider errors. Unicode source filenames
retain valid original characters when lowercasing would create invalid
combining marks, and generated-name validation failures return a controlled
422 response.

Nine offline regression methods extend the existing grounded and document
suites (eight in `artifacts.document_completion_test.py`, one in
`ai_frameworks.evaluation.grounded_capture_test.py`). The expected aggregate
inventory is now 2,121 executions, based on the historical S inventory plus
these nine methods; the full aggregate was not run. The focused run of the
grounded, graph-flow grounding, artifact document-completion and Phase 16.11
cross-surface suites executed 92 tests and passed. Provider interactions in
new tests are mocked; no external AI calls were made. No dependency, schema,
migration, frontend, acceptance-manifest or release-finalization changes were
introduced. Historical S checkpoints and their reported counts remain intact.
