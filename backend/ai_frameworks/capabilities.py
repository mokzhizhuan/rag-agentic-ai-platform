"""Phase 16 immutable operation-specific AI capability registry.

This is a static capability contract, not a runtime health check,
authorization service or replacement for existing execution guards.
"""

from dataclasses import dataclass
from types import MappingProxyType

SCHEMA = "ai-capabilities-v1"

ENGINES = (
    "custom",
    "langchain",
    "langgraph",
    "llamaindex",
    "langflow",
)

# Available in chat only: not part of benchmarks, quality reviews or workflows.
CHAT_ONLY_ENGINES = ("haystack",)

PROVIDERS = ("ollama", "openai")

LABELS = MappingProxyType({
    "custom": "Custom Python",
    "langchain": "LangChain",
    "langgraph": "LangGraph",
    "llamaindex": "LlamaIndex",
    "langflow": "Langflow",
    "haystack": "Haystack",
})


class CapabilityError(ValueError):
    """Unsupported or malformed execution capability."""


@dataclass(frozen=True)
class Capability:
    operation: str
    engine: str
    provider: str
    pipeline: str
    streaming: bool
    conditional: bool = False


def _build_registry():
    rows = {}

    def add(operation, engine, provider, pipeline,
            streaming=False, conditional=False):
        key = (operation, engine, provider)

        if key in rows:
            raise RuntimeError("Duplicate capability.")

        rows[key] = Capability(
            operation=operation,
            engine=engine,
            provider=provider,
            pipeline=pipeline,
            streaming=streaming,
            conditional=conditional,
        )

    # Direct text dispatch is different from graph execution.
    for engine in ("custom", "langchain", "llamaindex", "haystack"):
        add("direct_generation", engine, "ollama",
            "stream_with_engine", streaming=True)

    for engine in ("custom", "langchain", "haystack"):
        add("direct_generation", engine, "openai",
            "stream_with_engine", streaming=True)

    # Conservative local standard-RAG inventory.
    for engine in ENGINES:
        pipeline = (
            "langflow_rag" if engine == "langflow"
            else "graph_execution" if engine == "langgraph"
            else "chat_execution"
        )

        add("standard_rag", engine, "ollama", pipeline,
            streaming=engine != "langflow",
            conditional=engine == "langflow")

    for operation in ("advanced_rag", "deep_rag"):
        for engine in ("custom", "langchain", "llamaindex"):
            add(operation, engine, "ollama",
                "grounded_chat", streaming=True)

    add("advanced_agent", "langgraph", "ollama",
        "advanced_graph", streaming=True)

    for operation in ("benchmark", "quality_evaluation"):
        for engine in ENGINES:
            add(operation, engine, "ollama",
                "benchmark_capture",
                conditional=engine == "langflow")

    # Phase 16 schema 2 approved-evidence synthesis.
    # Langflow remains disabled for enterprise execution.
    for engine in ("custom", "langchain", "llamaindex", "langgraph"):
        add("enterprise_synthesis", engine, "ollama",
            "enterprise_workflow")

    return MappingProxyType(rows)


REGISTRY = _build_registry()

OPERATIONS = tuple(dict.fromkeys(
    row.operation for row in REGISTRY.values()
))


def require_capability(operation, engine, provider):
    """Reject unknown combinations without fallback or execution."""

    if any(type(value) is not str
           for value in (operation, engine, provider)):
        raise CapabilityError("Invalid capability selection.")

    result = REGISTRY.get((operation, engine, provider))

    if result is None:
        raise CapabilityError("Unsupported capability combination.")

    return result


def supports(operation, engine, provider):
    try:
        require_capability(operation, engine, provider)
    except CapabilityError:
        return False

    return True


def catalog():
    """Return fresh JSON-compatible static metadata."""

    return {
        "schema": SCHEMA,
        "scope": "static_capability_contract",
        "runtime_verified": False,
        "frameworks": [
            {"id": engine, "label": LABELS[engine]}
            for engine in (*ENGINES, *CHAT_ONLY_ENGINES)
        ],
        "providers": list(PROVIDERS),
        "operations": list(OPERATIONS),
        "capabilities": [
            {
                "operation": row.operation,
                "engine": row.engine,
                "provider": row.provider,
                "pipeline": row.pipeline,
                "streaming": row.streaming,
                "conditional": row.conditional,
            }
            for row in REGISTRY.values()
        ],
        "limitations": [
            "Static support does not establish runtime availability.",
            "Existing execution-specific guards remain authoritative.",
            "Conditional integrations require existing runtime checks.",
            "Unsupported catalog entries do not change legacy routes.",
            "Streaming transport may buffer generated answers.",
        ],
    }
