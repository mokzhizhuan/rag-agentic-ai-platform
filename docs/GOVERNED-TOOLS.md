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

## Local tools over MCP

**Automation → Local tools** runs two fixed tools through the official MCP Python SDK, in a child process over standard input and output. It is a real protocol exchange, not a mock.

| Tool | Effect | Approval |
|---|---|---|
| `library_overview` | Lists the caller's documents through a read-only database session | None |
| `create_draft` | Saves a private note in this application only | Always |

Both are off until listed. `RAG_MCP_TOOLS=library_overview=*;create_draft=rag-content-creator` grants each tool to everyone (`*`), a role, or one person (`user:<subject>`). With `RAG_MCP_APPROVERS` empty, people approve their own drafts. When it is set, someone else on that list must.

- An approval covers one request: person, owner, exact arguments, tool version and 15 minutes. Any change means a new request. Access is checked again when the tool runs.
- The owner's roles are recorded when the request is made and compared with the current settings when it runs. A role removed in Keycloak in between counts from the owner's next request. To stop a tool at once, change `RAG_MCP_TOOLS` and restart.
- If the reply is lost after sending, the request shows **Result unknown**. **Check result** looks for the saved draft; nothing is sent again.
- Results are limited to 16 KB, treated as untrusted text and never passed on as instructions. Audit events hold identifiers and outcomes only.
- No tool takes an address or a command, so there is nothing to redirect. Adding a tool that opens addresses would need its own network rules first.
- Tools run inside the web request with a 20-second limit.
