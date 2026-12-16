
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import StateGraph, START, END

from .checkpointer import open_checkpointer


class TestState(TypedDict):
    counter: int


def increment(state: TestState):

    return {
        "counter": state["counter"] + 1
    }


def build_test_graph(checkpointer):

    workflow = StateGraph(TestState)

    workflow.add_node(
        "increment",
        increment,
    )

    workflow.add_edge(
        START,
        "increment",
    )

    workflow.add_edge(
        "increment",
        END,
    )

    return workflow.compile(
        checkpointer=checkpointer
    )


def run_smoke_test():

    config = {
        "configurable": {
            "thread_id": f"smoke-test-{uuid4()}"
        }
    }

    # First database connection.
    with open_checkpointer() as checkpointer:

        graph = build_test_graph(checkpointer)

        result = graph.invoke(
            {"counter": 10},
            config,
        )

        print("Initial result:", result)

    # Open a new connection and restore state.
    with open_checkpointer() as checkpointer:

        graph = build_test_graph(checkpointer)

        snapshot = graph.get_state(config)

        print("Restored state:", snapshot.values)

        passed = snapshot.values.get("counter") == 11

        print(
            "Persistence test:",
            "PASS" if passed else "FAIL"
        )

        checkpoints = list(
            graph.get_state_history(config)
        )

        print(
            "Saved checkpoints:",
            len(checkpoints)
        )

        # Remove temporary test data.
        checkpointer.delete_thread(
            config["configurable"]["thread_id"]
        )

        print("Temporary test thread deleted.")

        if not passed:
            raise RuntimeError(
                "Checkpoint persistence test failed."
            )
