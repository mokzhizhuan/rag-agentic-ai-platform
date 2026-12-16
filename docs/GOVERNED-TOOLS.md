# Phase 16.5 - Governed Tool Integration

## Scope

Schema 4 introduces approved, sequential, read-only tool
execution into configurable enterprise workflows.

Supported synthesis frameworks:

- Custom Python
- LangChain
- LlamaIndex
- LangGraph

Local Ollama is the supported synthesis provider.

## Governed tools

- Calculator: native and local MCP transports.
- Knowledge search: explicitly scoped native transport.
- Document metadata: owner-scoped native transport.

The dispatcher is shared across the four frameworks.
Tool selection is explicit rather than autonomous.

## Execution boundaries

- Maximum three governed tool calls per workflow.
- Maximum one synthesis call.
- Mandatory human approval.
- Approval bound to tool identities and arguments.
- Sequential execution only.
- Explicit document scope.
- No unrestricted Python, SQL, shell or HTTP execution.
- No paid provider execution.
- No automatic replay of uncertain execution.

## Persistence

Migration 0003 adds the tool_results JSONB field to WorkflowRun.
Existing workflow records receive an empty result list.

Tool outputs are persisted separately from document citations
and generated answer content.

## Security

The enterprise-approval-binding-v3 contract binds the
approved tool configuration and synthesis target.

Tool results are validated before publication.
Owner and document authorization are rechecked.

Digest checks protect against inconsistent application state,
not a privileged database administrator rewriting all state.

## Verified acceptance

- Focused governed tool tests: 13 passed.
- Combined automated regression: 287 passed.
- New schema 4 database integration tests: 8 passed.
- Live workflow scenarios: 20 passed.
- Live security groups: 25 passed.
- Historical workflow records: 16 preserved.
- Synthetic database cleanup: passed.
- Live acceptance elapsed time: 391.24 seconds.

Focused test executions overlap the combined regression.

Live acceptance included native and local MCP calculator
execution, scoped knowledge search, document metadata,
approval, evaluation, abstention and cancellation.

All twelve supported answer scenarios used extractive fallback.
Four abstention scenarios avoided model generation.
Four cancellation scenarios passed at the approval boundary.

## Limitations

- Native timeout enforcement is cooperative.
- Cancellation during active tool execution is not established
  by the live approval-boundary cancellation tests.
- MCP knowledge search remains disabled for schema 4.
- Langflow enterprise execution remains disabled.
- Tool results are not injected into the synthesis prompt.
- Browser and Keycloak end-to-end acceptance remains pending.
- Full isolated database restoration is not established.
- Production security and resource review remain outstanding.

This is a local development milestone, not production acceptance.
