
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


def select_route(state: AgentState) -> str:

    return state["route"]


def build_agent_graph():

    workflow = StateGraph(AgentState)

    # Register graph nodes.
    workflow.add_node(
        "initialize",
        initialize_node,
    )

    workflow.add_node(
        "router",
        router_node,
    )

    workflow.add_node(
        "knowledge_search",
        knowledge_node,
    )

    workflow.add_node(
        "calculator",
        calculator_node,
    )

    workflow.add_node(
        "general",
        general_node,
    )

    workflow.add_node(
        "generate",
        generate_node,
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

    return workflow.compile()


agent_graph = build_agent_graph()
