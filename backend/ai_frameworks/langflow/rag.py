
import time

from knowledge.retrieval import retrieve_passages

from .config import get_langflow_config

from .context import (
    build_rag_context,
    NO_EVIDENCE_ANSWER,
)

from .client import run_langflow_rag

from .citations import validate_citations


def answer_with_langflow(
    question: str,
    owner_sub: str,
) -> dict:
    """Execute an owner-filtered Langflow RAG pipeline."""

    started = time.perf_counter()

    # 1. Validate the authenticated owner.
    if not isinstance(owner_sub, str) or not owner_sub.strip():
        raise ValueError(
            "Document owner is required."
        )

    # 2. Validate the question.
    if not isinstance(question, str):
        raise ValueError(
            "Question must be text."
        )

    question = question.strip()

    if not 2 <= len(question) <= 1000:
        raise ValueError(
            "Question must contain 2-1000 characters."
        )

    # 3. Confirm that the configured RAG workflow
    # is enabled and has valid configuration.
    get_langflow_config(rag=True)

    # 4. Retrieve only the owner's relevant documents.
    retrieval_started = time.perf_counter()

    passages = retrieve_passages(
        question,
        owner_sub,
    )

    retrieval_ms = round(
        (time.perf_counter() - retrieval_started) * 1000,
        2,
    )

    # 5. Build the bounded Langflow input.
    request_text, sources = build_rag_context(
        question,
        passages,
    )

    # 6. Skip generation if no usable evidence exists.
    if not sources:

        return {
            "engine": "langflow",
            "provider": "ollama",
            "mode": "rag",
            "answer": NO_EVIDENCE_ANSWER,
            "sources": [],
            "generation_performed": False,
            "citations": validate_citations(
                NO_EVIDENCE_ANSWER,
                [],
            ),
            "metrics": {
                "retrieval_ms": retrieval_ms,
                "generation_ms": None,
                "total_ms": round(
                    (time.perf_counter() - started) * 1000,
                    2,
                ),
                "retrieved_chunks": len(passages),
                "supplied_chunks": 0,
            },
        }

    # 7. Execute the configured Langflow workflow.
    generation_started = time.perf_counter()

    result = run_langflow_rag(
        request_text
    )

    generation_ms = round(
        (time.perf_counter() - generation_started) * 1000,
        2,
    )

    answer = result["answer"]

    # 8. Check generated citation references.
    citations = validate_citations(
        answer,
        sources,
    )

    # 9. Return the answer and Django-controlled sources.
    return {
        "engine": "langflow",
        "provider": "ollama",
        "mode": "rag",
        "answer": answer,
        "sources": sources,
        "generation_performed": True,
        "citations": citations,
        "metrics": {
            "retrieval_ms": retrieval_ms,
            "generation_ms": generation_ms,
            "total_ms": round(
                (time.perf_counter() - started) * 1000,
                2,
            ),
            "retrieved_chunks": len(passages),
            "supplied_chunks": len(sources),
        },
    }
