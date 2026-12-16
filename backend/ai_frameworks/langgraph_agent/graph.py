
from langgraph.graph import (
    StateGraph,
    START,
    END,
)

from .state import AgentState

from .nodes import (
    initialize_node,
    router_node,
    knowledge_node,
    calculator_node,
    general_node,
    generate_node,
)


def select_route(state) -> str:

    return state["route"]


def build_agent_graph(checkpointer=None, state_schema=AgentState, wrap_node=None):

    workflow = StateGraph(state_schema)
    wrap_node = wrap_node or (lambda name, fn: fn)

    # Register graph nodes.
    workflow.add_node(
        "initialize",
        wrap_node("initialize", initialize_node),
    )

    workflow.add_node(
        "router",
        wrap_node("router", router_node),
    )

    workflow.add_node(
        "knowledge_search",
        wrap_node("knowledge_search", knowledge_node),
    )

    workflow.add_node(
        "calculator",
        wrap_node("calculator", calculator_node),
    )

    workflow.add_node(
        "general",
        wrap_node("general", general_node),
    )

    workflow.add_node(
        "generate",
        wrap_node("generate", generate_node),
    )

    # Define standard edges.
    workflow.add_edge(
        START,
        "initialize",
    )

    workflow.add_edge(
        "initialize",
        "router",
    )

    # Define conditional edges.
    workflow.add_conditional_edges(
        "router",
        select_route,
        {
            "knowledge_search": "knowledge_search",
            "calculator": "calculator",
            "general": "general",
        },
    )

    # Merge all execution paths.
    workflow.add_edge(
        "knowledge_search",
        "generate",
    )

    workflow.add_edge(
        "calculator",
        "generate",
    )

    workflow.add_edge(
        "general",
        "generate",
    )

    workflow.add_edge(
        "generate",
        END,
    )

    return workflow.compile(checkpointer=checkpointer)


agent_graph = build_agent_graph()
