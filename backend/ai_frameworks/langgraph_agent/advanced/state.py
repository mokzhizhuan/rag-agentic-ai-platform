"""Request-local advanced agent state; not a checkpoint or API payload."""
from typing import Literal, TypedDict
from uuid import uuid4

AgentStatus = Literal['pending', 'running', 'completed', 'failed', 'cancelled']
Provider = Literal['ollama', 'openai']

class ExecutionLimits(TypedDict):
    max_iterations: int
    max_tool_calls: int
    max_model_calls: int

class ToolCall(TypedDict):
    call_id: str
    name: str
    arguments: dict[str, object]

class ToolResult(TypedDict):
    call_id: str
    name: str
    status: Literal['success', 'error']
    output: object

class AdvancedAgentState(TypedDict):
    schema_version: int
    run_id: str
    owner_sub: str
    conversation_id: int | None
    objective: str
    provider: Provider
    status: AgentStatus
    termination_reason: str | None
    limits: ExecutionLimits
    iteration_count: int
    tool_call_count: int
    model_call_count: int
    pending_tool_call: ToolCall | None
    tool_history: list[ToolResult]
    retrieved_evidence: list[dict]
    cancel_requested: bool
    final_answer: str
    error_code: str | None
    execution_path: list[str]


def create_advanced_state(objective: str, owner_sub: str, *,
                          provider: Provider = 'ollama',
                          conversation_id: int | None = None) -> AdvancedAgentState:
    """Build fresh private state from server-authorized request context.

    Identity and conversation authorization must be checked by the caller.
    This factory does not authorize database access or enforce execution budgets.
    """
    if not isinstance(objective, str) or not 2 <= len(objective.strip()) <= 1500:
        raise ValueError('Invalid objective.')
    if not isinstance(owner_sub, str) or not owner_sub.strip() or owner_sub != owner_sub.strip() or len(owner_sub) > 120:
        raise ValueError('Invalid owner identity.')
    if provider not in ('ollama', 'openai'):
        raise ValueError('Unsupported provider.')
    if conversation_id is not None and (type(conversation_id) is not int or conversation_id <= 0):
        raise ValueError('Invalid conversation identity.')
    return {
        'schema_version': 1, 'run_id': str(uuid4()), 'owner_sub': owner_sub,
        'conversation_id': conversation_id, 'objective': objective.strip(),
        'provider': provider, 'status': 'pending', 'termination_reason': None,
        'limits': {'max_iterations': 5, 'max_tool_calls': 5, 'max_model_calls': 6},
        'iteration_count': 0, 'tool_call_count': 0, 'model_call_count': 0,
        'pending_tool_call': None, 'tool_history': [], 'retrieved_evidence': [],
        'cancel_requested': False, 'final_answer': '', 'error_code': None,
        'execution_path': [],
    }
