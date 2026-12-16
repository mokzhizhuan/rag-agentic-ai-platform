# Phase 16.4 - Configurable Sequential Workflows

## Scope

Phase 16.4 introduces schema 3 configurable enterprise workflows
while preserving historical schema 1 and schema 2 behavior.

Supported synthesis frameworks:

- Custom Python
- LangChain
- LlamaIndex
- LangGraph

The supported provider is local Ollama.
Enterprise Langflow execution remains disabled.

## Architecture

- Immutable configurable step registry
- Typed input and output references
- Canonical sequential execution compiler
- Structural runtime state validation
- Schema-aware execution contracts
- Existing durable Celery orchestration
- PostgreSQL persistent workflow cursor and outputs
- Existing transactional publication guards

Schema 3 reuses existing database fields.
No database migration is required.

## Execution boundaries

- Maximum structural step count: eight
- Four currently supported executable sequences
- Exactly one retrieval and one synthesis operation
- Optional human approval and evaluation
- Explicit document scope required
- Maximum one synthesis call
- No parallel execution, loops or arbitrary expressions
- No arbitrary Python, shell, SQL or HTTP operations

## Security

Schema 3 preserves owner isolation, evidence reconstruction,
configuration validation and grounded result publication.

The versioned enterprise-approval-binding-v2 contract binds
approval to the persisted runtime configuration and exact
configurable synthesis target.

SHA-256 bindings provide application consistency checks.
They are not digital signatures or protection against a
privileged database administrator rewriting all related state.

Interrupted uncertain execution is not automatically replayed.

## Verified development evidence

- Configurable compiler: 29 test methods passed
- Runtime contracts: 20 test methods passed
- Execution compatibility: 23 test methods passed
- Combined contract regression: 146 passed
- Integrated database regression: 106 passed
- Schema 3 real evidence security: 14 passed
- Total combined automated executions: 266
- Live configurable workflows: 20 passed
- Live security groups: 13 passed
- Offline release tooling: 56 passed
- Historical workflow records: 16 preserved

These counts represent test executions and may overlap.

Live acceptance used synthetic owner records, pre-indexed
documents, real PostgreSQL retrieval, Celery and local Ollama.

Synthetic test records were cleaned up after acceptance.

## Live acceptance observations

All twelve supported-answer scenarios used extractive fallback.
All four abstention scenarios avoided model generation.
All four approval-boundary cancellation scenarios passed.

Request quotas remained enabled during live acceptance.
The acceptance harness handled temporary quota responses.

## Limitations

- Live authentication used synthetic authenticated test clients.
- Full browser and Keycloak acceptance remains outstanding.
- Native generation quality remains subject to strict grounding.
- Cancellation during active model inference is not established.
- Governed tools are deferred to Phase 16.5.
- Artifact integration is deferred to Phase 16.6.
- Quality calibration is deferred to Phase 16.8.
- Frontend workflow editing is deferred to Phase 16.9.
- Production security and resource review remain outstanding.
- Hosted CI and exact-candidate regression require separate
  release checkpoint verification.

This is a local development milestone, not production acceptance.
