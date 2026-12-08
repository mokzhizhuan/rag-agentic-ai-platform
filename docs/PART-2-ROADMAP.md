# Part 2 - Advanced Agentic AI Platform

## 1. Development Baseline

- Architecture review completed: 2026-12-07
- Part 1 release: v1.0.0-part1
- Baseline commit: 8e0140b6340642b127a8bdc322c46a11c1e1286d
- Development branch: phase11-agentic-ai
- Architecture review: Phase 11.0A-J completed
- Selected regression baseline: 160/160 passed
- Backend regression tests: 98/98 passed
- Frontend regression tests: 62/62 passed

Part 2 extends the existing application without replacing
the completed Part 1 architecture.

## 2. Existing Technology Stack

- React and TypeScript
- Django REST Framework
- Keycloak JWT authentication
- PostgreSQL and pgvector
- Docker Compose
- Ollama and optional OpenAI integration
- Custom Python RAG
- LangChain
- LangGraph
- LlamaIndex
- Langflow
- LangSmith
- Langfuse
- RAGAS

All five existing AI framework implementations are retained.

## 3. Part 2 Architecture Direction

LangGraph will serve as the primary advanced agent
orchestration framework.

LangChain will provide model integration and structured
tool-calling capabilities.

Custom Python services will provide trusted application
operations and baseline retrieval.

LlamaIndex will support advanced retrieval research.

Langflow will remain available for visual workflow
development and controlled workflow execution.

PostgreSQL will provide application persistence and
durable agent execution storage where appropriate.

Existing Part 1 graph execution must remain compatible.

## 4. Development Roadmap

| Phase | Objective | Status |
|---|---|---|
| 11.0 | Existing architecture review | Completed |
| 11.1A | Part 1 foundation hardening | Implemented; foundation regression recorded |
| 11.1B | Advanced agent architecture and state | Implemented |
| 11.2 | Secure central tool registry | Implemented |
| 11.3 | Structured tool calling and iterative LangGraph | Implemented |
| 11.4 | Durable execution state and persistence | Implemented |
| 11.5 | Sequential multi-agent orchestration | Implemented |
| 11.6 | Model Context Protocol integration | Implemented |
| 11.7 | Human-in-the-loop approvals | Implemented |
| 11.8 | Advanced agentic RAG | Implemented |
| 11.9 | Additional security and guardrails | Implemented |
| 11.10 | Agent evaluation and observability | Implemented |
| 11.11 | Resource and performance optimisation | Implemented |
| 11.12 | Integration and regression testing | Committed 53927da; live fixture 7/7 |
| 11.13 | Documentation and release | Release candidate; target regression, restore and tag pending |

## 5. Phase 11.1A - Foundation Hardening

- [x] 11.1A.1 Create and publish Part 2 branch
- [x] 11.1A.2 Document Part 2 roadmap
- [x] 11.1A.3 Reproduce attachment endpoint failure
- [x] 11.1A.4 Repair attachment data contract
- [x] 11.1A.5 Add attachment regression tests
- [ ] 11.1A.6 Compare duplicate worker functions
- [ ] 11.1A.7 Consolidate worker implementation
- [ ] 11.1A.8 Worker cancellation and concurrency tests
- [ ] 11.1A.9 SSE parser and frontend testing improvements
- [ ] 11.1A.10 Observability compatibility improvements
- [ ] 11.1A.11 Regression acceptance and Git checkpoint

## 6. Confirmed Technical Debt

### AGENT-001: Attachment data contract mismatch

Priority: High

The attachment extractor returns filename and text.
The streaming chat implementation directly accesses
saved_file_id, which is absent from temporary attachments.

The returned data contract has been verified at runtime.
Full endpoint failure reproduction remains pending.

Attachment retention behaviour must be established before
changing the implementation.

Resolution: Completed in Phase 11.1A.4-5.

- Confirmed runtime KeyError in temporary attachment processing.
- Corrected both streaming execution paths.
- Preserved temporary attachment retention behaviour.
- Improved frontend attachment colour contrast.
- Added nine automated attachment regression tests.
- All nine tests passed using TransactionTestCase.
- Existing 16 LangGraph regression tests passed.
- Frontend production build passed.
- Cumulative verified regression baseline: 169 tests.

Resolution: Completed in Phase 11.1A.6-8.

- Compared duplicate generation worker implementations.
- Removed 81 redundant lines.
- Preserved all active worker functions and Command class.
- Added atomic cancellation with PostgreSQL row locking.
- Preserved completed artifacts and running job states.
- Moved queued input file deletion to transaction.on_commit().
- Verified authenticated owner isolation.
- Added eight worker regression tests.
- Added eight cancellation regression tests.
- Added two concurrent PostgreSQL transaction tests.
- All 18 worker tests passed.
- Cumulative verified regression baseline: 187 tests.

Remaining limitations:
- Single generation worker deployment.
- In-flight provider cancellation remains best effort.
- Distributed leases and crash recovery are not yet implemented.

### AGENT-002: Duplicate generation worker definitions

Priority: High for foundation hardening

The generation worker contains two definitions each of:

- _cleanup
- _update
- process_job

Python AST inspection confirmed the duplicate definitions.

The later definitions replace the earlier definitions.
A runtime worker failure has not been established.

Compare behaviour and introduce regression coverage
before consolidating the implementation.

## 7. Additional Improvement Areas

- Worker cancellation race conditions
- In-flight provider cancellation limitations
- Frontend SSE parser boundary handling
- Frontend evaluation test command coverage
- Observability framework and node allowlists
- Shared retrieval validation rules
- Large streaming chat view responsibilities
- Tool-specific authorisation
- Durable agent execution and resumption
- Idempotency and approval handling
- Prompt injection and external data transfer controls

Potential defects must be distinguished from confirmed
runtime failures.

## 8. Regression Baseline

| Test Area | Passed |
|---|---:|
| JWT authentication | 18 |
| Langflow API security | 25 |
| LangGraph streaming | 16 |
| Document scope | 17 |
| Owner-isolated retrieval | 14 |
| Observability | 8 |
| Frontend evaluation scope | 53 |
| Frontend evaluation version | 9 |
| Total | 160 |

This is a selected regression baseline, not the entire
repository test suite or a production security certification.

Database-dependent Django tests must use an isolated
test database, never the existing application database.

Standalone persistence tests require separate connection
safety verification before execution.

## 9. Local Development Resource Constraints

Hardware observed during Phase 11.0I:

- AMD Ryzen 7 4800H, 8 cores and 16 logical processors
- NVIDIA GTX 1650, 4 GB VRAM
- 8 GB detected physical RAM
- 7.37 GiB usable Windows RAM
- 3.514 GiB Docker memory capacity
- Windows memory usage snapshot: 90.22 percent
- Six existing Docker services

Installed local models:

- llama3.2:latest
- qwen2.5:3b
- nomic-embed-text:latest

Initial development strategy:

- Retain existing Docker services
- Avoid unnecessary additional infrastructure
- Prefer local inference
- One active generation model at a time initially
- Sequential multi-agent execution
- Controlled test batches
- Preserve existing document embeddings

Proposed initial advanced agent limits:

- Concurrent agent runs: 1
- Concurrent model requests: 1
- Maximum agent iterations: 5
- Maximum tool calls per run: 5
- Initial context window: 4096 tokens
- Eligible read-only tool retries: 1

These are provisional engineering defaults, not measured
hardware capacity limits.

Native tool-calling performance remains unverified.

## 10. Security Requirements

- Enforce authenticated owner identity on the backend.
- Never trust model-supplied owner identity.
- Validate tool arguments before execution.
- Reject unknown or unauthorised tools.
- Preserve document scope and resource ownership.
- Keep credentials outside model context.
- Treat retrieved documents and tool results as untrusted.
- Bound model calls, tool calls and execution iterations.
- Require approval for designated restricted actions.
- Prevent duplicate external side effects during retries.
- Sanitize observability records before external export.
- Do not expose arbitrary shell or SQL execution.

Security controls must be introduced throughout
development, not deferred until Phase 11.9.

## 11. Development Acceptance Criteria

Each implementation phase should include:

1. Source review and implementation plan.
2. Focused code changes.
3. Automated regression tests.
4. Practical application verification where appropriate.
5. Security and resource impact review.
6. Documentation of limitations.
7. Git checkpoint when acceptance criteria are satisfied.

Existing Part 1 functionality must remain protected.

## 12. Outstanding Verification

- Full attachment streaming endpoint reproduction
- Worker concurrency and cancellation testing
- Live LangGraph checkpoint recovery
- Native model tool-calling reliability
- Advanced agent performance measurements
- Cross-laptop recovery acceptance
- Historical Git private-data audit
- Production deployment security review
- Missing physical RAM investigation

## 13. Review Report Storage

Local architecture review exports are stored outside
the repository in:

Downloads/RAG-Platform-Reviews/

Raw diagnostic exports, credentials, private runtime
data and database backups must not be committed.

## 14. Git Strategy

Preserve v1.0.0-part1 and the completed Part 1 branch.

Continue implementation on phase11-agentic-ai.

Do not rewrite the Part 1 release history.

Create meaningful commits after verified development
milestones.


## 15. Phase 11.13 release candidate (2026-12-08)

Phase 11.12 is committed at `53927daf0d6f2a04326a1c9aa258f00fbc078136`. The supplied live evidence records all seven synthetic agent fixtures passing after outstanding approvals were cleared. The historical roadmap checkpoints above are preserved as development history, not a current checklist or complete regression count.

Phase 11.13 provides the two UI corrections, current documentation, release regression runner, source audit, quiesced private backup, isolated logical database restore verification, and evidence gate. See [phase11-13-release.md](phase11-13-release.md). Final acceptance is conditional on target Docker execution and backup verification; do not label the candidate production-ready. No change to Part 1 release history.
