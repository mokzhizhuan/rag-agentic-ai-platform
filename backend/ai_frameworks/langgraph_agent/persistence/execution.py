"""Checkpoint only non-content graph state. Private input/output stays request-local."""
from typing import TypedDict
from uuid import uuid4

from ..graph import build_agent_graph
from .checkpointer import open_checkpointer


class CheckpointState(TypedDict, total=False):
    turn_id: str
    route: str
    execution_path: list[str]
    completed: bool


def stream_persistent(initial_state, thread_id, include_tokens=True):
    private = dict(initial_state)
    updates = {}

    def wrap(name, fn):
        def node(_state):
            data = fn(private)
            private.update(data)
            updates[name] = data
            # Never return raw questions, answers, passages or Django objects.
            return {
                "route": private.get("route", ""),
                "execution_path": list(private.get("execution_path", [])),
                "completed": name == "generate",
            }
        return node

    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 12}
    with open_checkpointer() as saver:
        graph = build_agent_graph(saver, CheckpointState, wrap)
        modes = ["updates", "custom"] if include_tokens else "updates"
        for item in graph.stream(
            {"turn_id": str(uuid4()), "route": "", "execution_path": [], "completed": False},
            config=config, stream_mode=modes, durability="sync",
        ):
            if include_tokens:
                kind, update = item
                if kind == "custom":
                    if isinstance(update, dict) and isinstance(update.get("text"), str):
                        yield {"token": update["text"]}
                    continue
            else:
                update = item
            for name in update:
                if name in updates:
                    yield {"node": name, "data": updates.pop(name)}
