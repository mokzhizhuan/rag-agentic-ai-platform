
"""Benchmark the real owner-isolated Langflow RAG pipeline."""

import os

from ai_frameworks.langflow.rag import (
    answer_with_langflow,
)

from ai_frameworks.langflow.exceptions import (
    LangflowDisabledError,
)

from ai_frameworks.langflow.config import (
    is_langflow_enabled,
)
from .metrics import calculate_source_metrics


def is_langflow_benchmark_enabled() -> bool:
    """Langflow benchmark execution is opt-in."""

    return (
        os.getenv(
            "LANGFLOW_BENCHMARK_ENABLED",
            "false",
        )
        .strip()
        .lower()
        == "true"
    )


def run_langflow_benchmark(
    question,
    owner_sub,
    provider="ollama",
    *,
    capture_context=False,
    document_ids=None,
    grounded=False,
):
    if grounded and (not capture_context or not document_ids or provider != "ollama"):
        raise ValueError("Invalid evidence-gated flow capture.")
    """Execute Langflow and normalize its benchmark metrics."""


    # 1. Protect the benchmark execution boundary.
    if not is_langflow_enabled():
        raise LangflowDisabledError(
            "Langflow integration is disabled."
        )

    if not is_langflow_benchmark_enabled():
        raise LangflowDisabledError(
            "Langflow benchmarking is disabled."
        )

    # Document-scoped execution is internal only.
    if document_ids is not None and not capture_context:
        raise ValueError(
            "Document scope requires internal evaluation capture."
        )


    # 2. Local provider only.
    if provider != "ollama":
        raise ValueError(
            "Langflow benchmarks support Ollama only."
        )

    # 3. Require an authenticated owner.
    if not isinstance(owner_sub, str) or not owner_sub.strip():
        raise ValueError(
            "Document owner is required."
        )

    # 4. Execute the existing secure RAG service.
    scope_kwargs = (
        {}
        if document_ids is None
        else {"document_ids": document_ids}
    )

    if grounded:
        scope_kwargs["grounded"] = True
    response = answer_with_langflow(
        question,
        owner_sub,
        capture_context=capture_context,
        **scope_kwargs,
    )

    answer = response["answer"]
    sources = response["sources"]
    rag_metrics = response["metrics"]

    # 5. Calculate citation and source statistics
    # against the evidence actually supplied.
    source_metrics = calculate_source_metrics(
        sources,
        answer,
    )

    # 6. Normalize metrics to the existing benchmark
    # response format.
    metrics = {
        **source_metrics,

        "routing_ms": None,

        "retrieval_ms": rag_metrics["retrieval_ms"],

        # Langflow does not stream its answer.
        "first_token_ms": None,
        "end_to_end_first_token_ms": None,

        "generation_ms": rag_metrics["generation_ms"],
        "total_ms": rag_metrics["total_ms"],

        # Preserve the actual retrieval count.
        "retrieved_chunks": rag_metrics["retrieved_chunks"],

        # Number of passages actually supplied.
        "supplied_chunks": rag_metrics["supplied_chunks"],

        "graph_nodes": None,
    }

    # 7. Match the existing benchmark response schema.
    result = {
        "engine": "langflow",
        "provider": provider,

        # This is the expected model configured in the
        # exported Langflow workflow, not runtime attestation.
        "model": "llama3.2:latest",

        "generation_performed": (
            response["generation_performed"]
        ),

        "metrics": metrics,
        "answer": answer,
        "sources": sources,
    }

    if grounded:
        result["grounding_status"] = response["grounding_status"]

    # 8. Optional internal evaluation capture.
    if capture_context:

        result["retrieved_contexts"] = (
            response["retrieved_contexts"]
        )

    return result
