
from typing import Literal, TypedDict


AgentRoute = Literal[
    "knowledge_search",
    "calculator",
    "general"
]

AgentMode = Literal[
    "auto",
    "rag",
    "agent"
]


class AgentState(TypedDict, total=False):

    # Request information
    question: str
    owner_sub: str
    provider: str
    mode: AgentMode

    history: list
    memory_context: str
    attachment_passages: list[dict]
    force_knowledge: bool

    # Routing information
    route: AgentRoute

    # Knowledge retrieval
    passages: list[dict]

    # Internal evaluation document scope
    document_ids: list[int] | tuple[int, ...] | None

    grounded_evaluation: bool
    grounding_status: str
    generation_performed: bool

    # Calculator result
    tool_result: str

    # Final response
    answer: str

    # Execution information
    execution_path: list[str]
    error: str

    # Internal timing metadata (not exposed by chat SSE adapter).
    routing_seconds: float
    retrieval_seconds: float
    generation_seconds: float | None
    first_token_seconds: float | None
    first_token_at: float | None
