# Phase 16.3 - Multi-framework Enterprise Workflows

## Scope

Extend the existing durable enterprise workflow system with
versioned multi-framework synthesis while preserving schema 1
compatibility and existing security controls.

This is a local development implementation, not a production
deployment or production security certification.

## Supported execution

Schema 2 enterprise synthesis supports:

- Custom Python
- LangChain
- LlamaIndex
- LangGraph

All four use local Ollama inference.

LangGraph uses a bounded synthesis graph with Custom Python
underlying generation. It is not an unrestricted autonomous agent.

Enterprise Langflow synthesis remains disabled. Existing supported
Langflow operations are unaffected.

The capability registry contains 31 static operation, framework and
provider combinations. Registration does not guarantee runtime availability.

## Architecture

1. Submit a versioned workflow through Django REST Framework.
2. Persist workflow identity, inputs and state in PostgreSQL.
3. Use Celery and Redis to schedule bounded workflow steps.
4. Retrieve owner-authorized evidence through pgvector.
5. Reconstruct and bind the approved evidence and runtime configuration.
6. Pause at the human approval boundary when required.
7. Execute synthesis using the selected local framework.
8. Validate grounding, ownership, configuration and provenance.
9. Publish results through transactional database checks.
10. Revalidate completed output before API disclosure.

## Security controls

- Owner-scoped workflow and document authorization.
- Explicit document scope validation.
- Immutable execution identity checks against published versions.
- Approval and execution bindings.
- Evidence and configuration drift detection.
- Approval replay rejection.
- Cross-owner approval and cancellation rejection.
- Transactional document and chunk locking.
- Cancellation and deadline checks.
- Grounded output validation and safe abstention.
- Persistent framework and generation provenance.
- Request throttling retained during live acceptance.
- Local inference configuration enforcement.

Binding hashes detect inconsistent or changed application state.
They are not protection against a privileged database administrator
capable of rewriting all related records.

Transactional publication prevents disclosure of changed evidence
under the tested conditions. Comprehensive deadlock resistance and
concurrent production load behavior have not been established.

## Database migration

Migration 0002_framework_execution_binding adds:

- approval_binding
- execution_binding
- provenance

The fields are additive JSON fields.

All 100 inspected historical job records were preserved, including
16 enterprise workflow runs.

A protected PostgreSQL pre-migration dump and an encrypted archive
were created and verified for readability and matching contents.
A fresh isolated database restore was not performed.

## Local acceptance evidence

Focused automated regression: 144/144 passed.

Direct live native synthesis: 16/16 passed.

Live Celery workflow scenarios: 16/16 passed across four frameworks.

- 12 supported generation scenarios returned grounded answers.
- All 12 used extractive fallback.
- Four insufficient-evidence scenarios abstained without generation.

Live security scenario groups: 13/13 passed.

These comprise nine initial security groups and four cancellation
groups. Counts represent acceptance executions and scenario groups,
not necessarily independent or unique tests.

Cancellation at the human approval boundary passed for all four
frameworks. No synthesis step executed after cancellation.

Rate limiting was observed through HTTP 429. The acceptance client
respected the retry interval without changing application quotas.

Synthetic fixtures were removed and all 16 historical workflow
records remained present.

## Known limitations

- Lexical evidence sufficiency can reject semantically answerable
  paraphrases.
- All supported live answers required extractive fallback.
- Live acceptance used simulated DRF authentication, rather than
  independently validating Keycloak JWT authentication.
- Synthetic documents were indexed directly; file upload and parsing
  were not independently exercised by this acceptance batch.
- Live cancellation verified prevention of synthesis before approval,
  not interruption of an already-running inference call.
- Enterprise Langflow execution remains disabled because deployed
  workflow integrity verification alone cannot eliminate mutable
  runtime and data-handling risks.
- Celery runs as root inside its container.
- Hosted CI for the eventual Phase 16.3 commit remains unverified.
- Production deployment and isolated recovery remain unverified.

## Deferred improvements

Phase 16.8:

- Question normalization and paraphrase robustness.
- Controlled synonym normalization.
- Semantic evidence sufficiency.
- False-abstention measurement.
- Reduction of unnecessary extractive fallback.
- Grounding quality and provenance evaluation.

Phase 16.9:

- Unified frontend workflow workspace.
- Browser-based capability and authentication integration.

Phase 16.10:

- Container privilege hardening.
- Concurrent workload and resource verification.
- Broader security testing.

Phase 16.12:

- Final release gate compatibility.
- Documentation and CI consolidation.
- Backup and recovery acceptance.
- Final Phase 16 release checkpoint.

## Regression registration

The phase16-enterprise-workflows suite includes:

- enterprise_workflows.bindings_test
- enterprise_workflows.synthesis_test
- enterprise_workflows.langflow_integrity_test
- enterprise_workflows.schema_two_integration_test
- enterprise_workflows.real_evidence_integration_test

Earlier regression suites remain unchanged.

Full regression results and the exact commit identity are recorded
during finalization.
