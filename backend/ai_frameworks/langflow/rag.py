
import json
import time

from knowledge.retrieval import retrieve_passages
from knowledge.embeddings import config as embedding_config
from knowledge.retrieval_security import require_local_embedding, reauthorize_passages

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
    *,
    capture_context: bool = False,
    document_ids=None,
    grounded=False,
) -> dict:
    if grounded and (not capture_context or not document_ids):
        raise ValueError("Evidence-gated flow requires internal scoped capture.")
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

    # 3. Confirm valid RAG workflow configuration.
    get_langflow_config(rag=True)
    embedding_configuration = require_local_embedding(embedding_config())

    # 4. Retrieve authorized passages.
    retrieval_started = time.perf_counter()

    if document_ids is None:

        passages = retrieve_passages(
            question,
            owner_sub,
        )

    else:

        passages = retrieve_passages(
            question,
            owner_sub,
            document_ids=document_ids,
        )

    retrieval_ms = round(
        (time.perf_counter() - retrieval_started) * 1000,
        2,
    )

    # 5. Reauthorize normal evidence before constructing a dispatch payload.
    require_local_embedding(embedding_config(), expected=embedding_configuration)
    if not grounded and passages:
        passages = reauthorize_passages(
            passages, owner_sub, document_ids, expected=embedding_configuration
        )
    # Grounded mode retains its existing full-record registry validation below.
    request_text, sources = build_rag_context(
        question,
        passages,
    )

    # Gate the exact bounded evidence that would be supplied to the workflow.
    if grounded:
        from knowledge.chat_grounding import evidence_sufficient
        from knowledge.grounding import ABSTENTION
        from ai_frameworks.evaluation.grounded_capture import registry_for
        # Revalidate full retrieved records before trusting their bounded excerpts.
        registry_for(question, passages, owner_sub, document_ids)
        contexts = [p['text'] for p in json.loads(request_text)['source_passages']] if sources else []
        registry = [dict(citation_id=i+1, excerpts=[text]) for i, text in enumerate(contexts)]
        if not evidence_sufficient(question, registry):
            return dict(engine="langflow", provider="ollama", mode="rag", answer=ABSTENTION,
                sources=sources, retrieved_contexts=contexts, generation_performed=False,
                grounding_status="insufficient_evidence", citations=validate_citations(ABSTENTION,sources),
                metrics=dict(retrieval_ms=retrieval_ms, generation_ms=None,
                    total_ms=round((time.perf_counter()-started)*1000,2),
                    retrieved_chunks=len(passages), supplied_chunks=0))

    # 6. Skip generation without usable evidence.
    if not sources:

        response = {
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

        if capture_context:
            response["retrieved_contexts"] = []

        return response

    # 7. Execute Langflow generation.
    generation_started = time.perf_counter()

    result = run_langflow_rag(
        request_text
    )

    generation_ms = round(
        (time.perf_counter() - generation_started) * 1000,
        2,
    )

    answer = result["answer"]

    # 8. Validate citation indices.
    citations = validate_citations(
        answer,
        sources,
    )

    # 9. Construct the normal response.
    response = {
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

    if grounded:
        response["grounding_status"] = "workflow_output_unverified"

    # 10. Optional internal evaluation context.
    # Capture exactly the bounded evidence supplied
    # to Langflow, rather than the shorter excerpts.
    #
    # Disabled by default.
    # Never expose this as a client-controlled option.
    if capture_context:

        payload = json.loads(request_text)

        response["retrieved_contexts"] = [
            passage["text"]
            for passage in payload["source_passages"]
        ]

    return response
