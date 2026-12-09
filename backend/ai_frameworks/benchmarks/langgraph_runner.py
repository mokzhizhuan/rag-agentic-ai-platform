
"""Measure the real LangGraph workflow in Standard RAG mode."""

import os
from time import perf_counter

from ai_frameworks.langgraph_agent.runner import stream_agent

from .metrics import (
    milliseconds,
    calculate_source_metrics,
)


def run_langgraph_benchmark(
    question,
    owner_sub,
    provider="ollama",
    *,
    capture_context=False,
    document_ids=None,
    grounded=False,
):
    if grounded and (not capture_context or not document_ids or provider != "ollama"):
        raise ValueError("Invalid grounded graph capture.")
    if document_ids is not None and not capture_context:
        raise ValueError(
            "Document scope requires internal evaluation capture."
        )

    scope_kwargs = (
        {}
        if document_ids is None
        else {"document_ids": document_ids}
    )
    if grounded:
        scope_kwargs["grounded"] = True
    started = perf_counter()

    state = {}
    nodes = []

    for event in stream_agent(
        question,
        owner_sub,
        provider=provider,
        mode="rag",
        include_tokens=True,
        **scope_kwargs,
    ):
        if "node" in event:
            nodes.append(event["node"])
            state.update(event.get("data") or {})

    finished = perf_counter()

    if (
        state.get("route") != "knowledge_search"
        or not state.get("answer")
    ):
        raise RuntimeError(
            "Incomplete LangGraph RAG execution"
        )

    passages = state.get("passages", [])
    answer = state["answer"]

    def ms(key):
        value = state.get(key)

        return (
            milliseconds(value)
            if value is not None
            else None
        )

    first = state.get("first_token_at")

    metrics = {
        "routing_ms": ms("routing_seconds"),
        "retrieval_ms": ms("retrieval_seconds"),
        "first_token_ms": ms("first_token_seconds"),
        "end_to_end_first_token_ms": (
            milliseconds(first - started)
            if first is not None
            else None
        ),
        "generation_ms": ms("generation_seconds"),
        "total_ms": milliseconds(finished - started),
        "graph_nodes": len(nodes),
    }

    metrics.update(
        calculate_source_metrics(
            passages,
            answer,
        )
    )

    result = {
        "engine": "langgraph",
        "provider": provider,
        "model": os.getenv(
            "OLLAMA_CHAT_MODEL",
            "llama3.2",
        ),
        "generation_performed": state["generation_performed"] if grounded else first is not None,
        "metrics": metrics,
        "answer": answer,
        "execution_path": nodes,
        "sources": [
            {
                "document_id": p["document_id"],
                "filename": p["filename"],
                "page": p["page"],
                "chunk_index": p["chunk_index"],
                "similarity": p["similarity"],
                "excerpt": p["text"][:600],
            }
            for p in passages
        ],
    }

    if grounded:
        result["grounding_status"] = state["grounding_status"]
    if capture_context:
        result["retrieved_contexts"] = [
            p["text"] if grounded else p["text"][:1200]
            for p in passages
        ]

    return result
