"""Opt-in research workflow. Pass the authenticated subject from trusted code."""
from time import monotonic
from typing import TypedDict

from .advanced_search import search
from .evidence_graph import decompose, retrieve_graph


class State(TypedDict, total=False):
    plan: list
    trace: list
    context: dict
    result: dict
    saved_id: int
    status: str


def _context(owner, conversation_id, recall):
    from chat.memory import active_memories
    from chat.models import Conversation
    history, notes = [], []
    if conversation_id is not None:
        conversation = Conversation.objects.filter(pk=conversation_id, owner_sub=owner,
                                                   archived=False).first()
        if conversation is None:
            raise ValueError("Conversation unavailable")
        messages = conversation.messages.order_by("-pk").values_list("role", "content")[:6]
        history = [(role, text[:500]) for role, text in reversed(list(messages))]
    if recall:
        notes = [s[:1200] for s in active_memories(owner, conversation_id)
                 .order_by("-pk").values_list("content", flat=True)[:5]]
    return {"history": history, "notes": notes}


def _save(owner, note):
    from chat.models import UserMemory
    return UserMemory.objects.create(owner_sub=owner, content=note, source='research').pk


def run(question, owner_sub, *, document_ids, metadata_filters=None,
        conversation_id=None, recall=False, save_note=None, cancelled=lambda: False,
        timeout=60, max_steps=5, engine="langgraph"):
    """Build an evidence packet. Limits are cooperative between tool calls."""
    parts = decompose(question)
    if not isinstance(owner_sub, str) or not 1 <= len(owner_sub.strip()) <= 120:
        raise ValueError("Owner required")
    if (not isinstance(document_ids, (list, tuple)) or not document_ids or
            any(type(i) is not int or i < 1 for i in document_ids) or
            len(set(document_ids)) != len(document_ids)):
        raise ValueError("Explicit unique document IDs required")
    ids = list(document_ids)
    if conversation_id is not None and (type(conversation_id) is not int or conversation_id < 1):
        raise ValueError("Invalid conversation")
    if type(recall) is not bool or (save_note is not None and
            (not isinstance(save_note, str) or not 1 <= len(save_note.strip()) <= 1200)):
        raise ValueError("Invalid memory options")
    if (type(timeout) not in (int, float) or not 0 < timeout <= 300 or
            type(max_steps) is not int or not 1 <= max_steps <= 5):
        raise ValueError("Invalid limits")
    if engine not in ("langgraph", "local"):
        raise ValueError("Invalid engine")
    deadline = monotonic() + timeout
    plan = ["context"] if conversation_id is not None or recall else []
    plan += ["graph" if len(parts) > 1 or len(ids) > 1 else "search", "review"]
    if save_note is not None:
        plan.append("save")
    initial = State(plan=plan, trace=[], status="running")
    scope = dict(document_ids=ids, metadata_filters=metadata_filters)

    def guard():
        if cancelled():
            return "cancelled"
        if monotonic() >= deadline:
            return "timeout"
        return None

    def step(state):
        count = len(state["trace"])
        stop = guard()
        if stop or count >= max_steps:
            return dict(state, status=stop or "step_limit")
        tool = state["plan"][count]
        start = monotonic()
        update = {}
        if tool == "context":
            update["context"] = _context(owner_sub, conversation_id, recall)
        elif tool == "graph":
            update["result"] = retrieve_graph(question, owner_sub, **scope)
        elif tool in ("search", "fallback"):
            hits = search(question, owner_sub, **scope, top_k=4)["advanced"]
            fields = ("chunk_id", "document_id", "filename", "page", "chunk_index")
            evidence = [dict({k: h.get(k) for k in fields}, excerpt=h["text"][:1200])
                        for h in hits]
            update["result"] = dict(evidence=evidence, links=[], questions=[question])
        elif tool == "review":
            if not state["result"]["evidence"] and "graph" in state["plan"] and len(parts) > 1:
                update["plan"] = plan[:count+1] + ["fallback"] + plan[count+1:]
        elif tool == "save":
            update["saved_id"] = _save(owner_sub, save_note.strip())
        else:
            raise ValueError("Unknown tool")
        event = dict(tool=tool, elapsed_ms=round((monotonic()-start)*1000, 2))
        out = dict(state, **update, trace=state["trace"] + [event])
        if tool != "save" and (stop := guard()):
            out["status"] = stop
        elif len(out["trace"]) == len(out["plan"]):
            out["status"] = "complete" if out["result"]["evidence"] else "no_evidence"
        return out

    if engine == "local":
        state = initial
        while state["status"] == "running":
            state = step(state)
        return state

    from langgraph.graph import END, START, StateGraph
    graph = StateGraph(State)
    graph.add_node("execute", step)
    graph.add_edge(START, "execute")
    graph.add_conditional_edges("execute", lambda s: "again" if s["status"] == "running" else "done",
                                {"again": "execute", "done": END})
    return graph.compile().invoke(initial, config={"recursion_limit": 12})
