import math

from config.text_providers import TEXT_PROVIDERS


ALLOWED_ENGINES = {
    "custom",
    "langchain",
    "langgraph",
    "llamaindex",
    "langflow",
    "haystack",
}
ALLOWED_PROVIDERS = {
    *TEXT_PROVIDERS,
    "synthetic",
}

ALLOWED_ROUTES = {
    "calculator",
    "knowledge_search",
    "attachment_search",
    "general",
    "web_search",
    "advanced",
    "multi",
}

ALLOWED_STATUSES = {
    "success",
    "error",
    "interrupted",
    "cancelled",
}

# Fixed codes only. Never add provider messages or exception text here.
ALLOWED_REASONS = {
    "provider_unavailable",
    "provider_rate_limited",
    "partial_answer",
    "invalid_calculation",
    "conversation_busy",
    "edit_unavailable",
}


def sanitize_metadata(metadata: dict) -> dict:

    safe = {}
    if not isinstance(metadata, dict):
        return safe

    allowed_fields = {
        "engine": ALLOWED_ENGINES,
        "provider": ALLOWED_PROVIDERS,
        "route": ALLOWED_ROUTES,
        "status": ALLOWED_STATUSES,
        "reason": ALLOWED_REASONS,
    }

    for field, allowed in allowed_fields.items():

        value = metadata.get(field)

        if isinstance(value, str) and value in allowed:
            safe[field] = value

    for field in ("duration_ms", "routing_ms", "retrieval_ms", "generation_ms", "first_token_ms", "end_to_end_first_token_ms"):
        duration = metadata.get(field)
        if type(duration) in (int, float) and 0 <= duration <= 1e12 and math.isfinite(duration):
            safe[field] = round(duration, 2)

    for field in (
        "input_tokens",
        "output_tokens",
        "retrieved_chunks",
        "graph_nodes",
    ):

        value = metadata.get(field)

        if type(value) is int and 0 <= value <= 10**9:
            safe[field] = value

    for field, cap in (("agent_iterations", 5), ("agent_tool_calls", 5), ("agent_model_calls", 6), ("agent_tool_errors", 5), ("multi_tasks", 4), ("multi_model_calls", 10)):
        value = metadata.get(field)
        if type(value) is int and 0 <= value <= cap:
            safe[field] = value

    if isinstance(metadata.get("execution_path"), list):
        safe["execution_path"] = sanitize_nodes(metadata["execution_path"])
    return safe


ALLOWED_NODES = {"initialize", "router", "knowledge_search", "calculator", "general", "generate",
                 "advanced_initialize", "advanced_plan", "advanced_tool", "advanced_observe", "advanced_finalize",
                 "multi_supervisor", "multi_knowledge", "multi_calculation", "multi_general", "multi_synthesis", "multi_verification"}

def sanitize_nodes(nodes):
    if not isinstance(nodes, (list, tuple)):
        return []
    return [n for n in nodes if isinstance(n, str) and n in ALLOWED_NODES][:32]
