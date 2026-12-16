from datetime import datetime, timezone
from ai_frameworks.observability.recorder import record

import os
import math
import random
from time import perf_counter

from pgvector.django import CosineDistance

from knowledge.models import KnowledgeChunk
from knowledge.document_scope import apply_document_scope
from knowledge.embeddings import embed, config
from knowledge.retrieval_security import (
    require_embedding_configuration, reauthorize_passages, validate_query,
    validate_vector, validate_search_options,
)

from ai_frameworks.engine import stream_with_engine

from ai_frameworks.langchain_rag import (
    retrieve_passages as langchain_retrieve_passages,
)
from ai_frameworks.llamaindex_rag import (
    retrieve_passages as llamaindex_retrieve_passages,
)
from .metrics import (
    milliseconds,
    calculate_source_metrics,
)


from .langgraph_runner import run_langgraph_benchmark

from .langflow_runner import (
    run_langflow_benchmark,
    is_langflow_benchmark_enabled,
)

from ai_frameworks.langflow.config import (
    is_langflow_enabled,
)
DEFAULT_BENCHMARK_ENGINES = (
    "custom",
    "langchain",
    "langgraph",
    "llamaindex",
)

BENCHMARK_ENGINES = (
    *DEFAULT_BENCHMARK_ENGINES,
    "langflow",
)


def custom_retrieve(
    question,
    owner_sub,
    *,
    document_ids=None,
):
    """Retrieve documents using the original Python approach."""

    question = validate_query(question)
    provider, model = config()

    top_k = max(
        1,
        min(int(os.getenv("RAG_TOP_K", "2")), 20)
    )

    threshold = float(
        os.getenv("RAG_MIN_SIMILARITY", "0.15")
    )
    validate_search_options(top_k, threshold)

    base = apply_document_scope(
        queryset=KnowledgeChunk.objects.all(),
        owner_sub=owner_sub,
        document_ids=document_ids,
        provider=provider,
        model=model,
    )

    if not base.exists():
        return []

    vector = validate_vector(embed([question])[0])

    chunks = list(
        base.select_related("document")
        .annotate(
            distance=CosineDistance(
                "embedding",
                vector
            )
        )
        .order_by("distance", "pk")[:top_k]
    )

    passages = []

    for chunk in chunks:

        if chunk.distance is None:
            continue

        similarity = 1 - float(chunk.distance)

        if not math.isfinite(similarity):
            continue

        if similarity < threshold:
            continue

        passages.append({
            "document_id": chunk.document_id,
            "filename": chunk.document.filename,
            "page": chunk.page,
            "chunk_index": chunk.index,
            "text": chunk.text,
            "similarity": round(similarity, 4),
        })

    return passages


def _run_benchmark(
    question,
    owner_sub,
    engine,
    provider="ollama",
    *,
    capture_context=False,
    document_ids=None,
    grounded=False,
):
    """Measure one complete document-grounded AI pipeline."""

    if engine not in BENCHMARK_ENGINES:
        raise ValueError(
            "Unsupported benchmark engine."
        )

    if not owner_sub:
        raise ValueError(
            "Document owner is required."
        )

    if provider != "ollama":
        raise ValueError(
            "Initial benchmarks support Ollama only."
        )

    # Validate scope before any retrieval or dispatch.
    # Scoped retrieval is reserved for internal evaluation.
    if document_ids is not None and not capture_context:
        raise ValueError(
            "Document scope requires internal evaluation capture."
        )

    if grounded and (not capture_context or not document_ids or engine not in BENCHMARK_ENGINES):
        raise ValueError("Grounded capture requires supported internal scoped execution.")

    # Grounded/internal local-only execution must reject external embeddings.
    # Preserve configured OpenAI embeddings for standard native Custom/LangChain.
    question = validate_query(question)
    local_only = grounded or engine in ("llamaindex", "langflow")
    embedding_configuration = require_embedding_configuration(config(), local_only=local_only)

    if engine == "langgraph":

        scope_kwargs = (
            {}
            if document_ids is None
            else {"document_ids": document_ids}
        )

        if grounded:
            scope_kwargs["grounded"] = True

        return run_langgraph_benchmark(
            question,
            owner_sub,
            provider,
            capture_context=capture_context,
            **scope_kwargs,
        )

    if engine == "langflow":

        scope_kwargs = (
            {}
            if document_ids is None
            else {"document_ids": document_ids}
        )

        if grounded:
            scope_kwargs["grounded"] = True

        return run_langflow_benchmark(
            question,
            owner_sub,
            provider,
            capture_context=capture_context,
            **scope_kwargs,
        )
    started_at = perf_counter()

    retrieval_started = perf_counter()

    if engine == "langchain":

        scope_kwargs = (
            {}
            if document_ids is None
            else {"document_ids": document_ids}
        )

        passages = langchain_retrieve_passages(
            question,
            owner_sub,
            **scope_kwargs,
        )

    elif engine == "llamaindex":

        scope_kwargs = (
            {}
            if document_ids is None
            else {"document_ids": document_ids}
        )

        passages = llamaindex_retrieve_passages(
            question,
            owner_sub,
            **scope_kwargs,
        )

    else:

        scope_kwargs = (
            {}
            if document_ids is None
            else {"document_ids": document_ids}
        )

        passages = custom_retrieve(
            question,
            owner_sub,
            **scope_kwargs,
        )

    retrieval_finished = perf_counter()

    answer_parts = []
    first_token_at = None

    generation_started = perf_counter()

    generation_performed = bool(passages)
    grounding_status = None
    require_embedding_configuration(config(), expected=embedding_configuration, local_only=local_only)
    if grounded:
        from ai_frameworks.evaluation.grounded_capture import registry_for, generate
        registry = registry_for(question, passages, owner_sub, document_ids)
        answer, generation_performed, grounding_status = generate(question, registry, engine, stream_with_engine)
        # Sources and judge contexts are the exact numbered evidence sent to generation.
        original = {(p['document_id'], p['chunk_index']): p for p in passages}
        passages = [dict(original[(r['document_id'], r['chunk_index'])], text='\n'.join(r['excerpts'])) for r in registry]
    elif passages:
        passages = reauthorize_passages(
            passages, owner_sub, document_ids, expected=embedding_configuration, local_only=local_only
        )

        for token in stream_with_engine(
            question=question,
            passages=passages,
            history=[],
            provider_override=provider,
            memory_context="",
            engine=engine,
        ):

            if token:

                if first_token_at is None:
                    first_token_at = perf_counter()

                answer_parts.append(token)

        answer = "".join(answer_parts).strip()

        if not answer:
            raise RuntimeError(
                "The model returned an empty answer."
            )

    else:

        answer = (
            "I could not find enough information "
            "in your uploaded documents to answer that."
        )

    generation_finished = perf_counter()

    metrics = {
        "retrieval_ms": milliseconds(
            retrieval_finished - retrieval_started
        ),

        "first_token_ms": (
            milliseconds(
                first_token_at - generation_started
            )
            if first_token_at is not None else None
        ),

        "end_to_end_first_token_ms": (
            milliseconds(
                first_token_at - started_at
            )
            if first_token_at is not None else None
        ),

        "generation_ms": (
            milliseconds(
                generation_finished - generation_started
            )
            if generation_performed else None
        ),

        "total_ms": milliseconds(
            generation_finished - started_at
        ),
    }

    metrics.update(
        calculate_source_metrics(
            passages,
            answer,
        )
    )

    result = {
        "engine": engine,
        "provider": provider,
        "model": os.getenv(
            "OLLAMA_CHAT_MODEL",
            "llama3.2"
        ),
        "generation_performed": generation_performed,
        "metrics": metrics,
        "answer": answer,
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
        result["grounding_status"] = grounding_status
    if capture_context:
        result["retrieved_contexts"] = [
            p["text"] if grounded else p["text"][:1200]
            for p in passages
        ]

    return result


def run_benchmark(question, owner_sub, engine, provider="ollama"):
    started = datetime.now(timezone.utc)
    clock = perf_counter()
    meta = {"engine": engine, "provider": provider, "route": "knowledge_search", "status": "error"}
    nodes = []
    try:
        result = _run_benchmark(question, owner_sub, engine, provider)
        metrics = result["metrics"]
        meta.update({k: metrics.get(k) for k in ("routing_ms", "retrieval_ms", "generation_ms", "first_token_ms", "end_to_end_first_token_ms", "retrieved_chunks", "graph_nodes")})
        nodes = result.get("execution_path", [])
        meta["status"] = "success"
        return result
    finally:
        record(owner_sub, "benchmark", started, clock, meta, nodes)



def validate_selection(engines, order):
    """Validate the requested benchmark frameworks."""

    if (
        not isinstance(engines, (list, tuple))
        or not 2 <= len(engines) <= len(BENCHMARK_ENGINES)
        or any(
            not isinstance(e, str)
            or e not in BENCHMARK_ENGINES
            for e in engines
        )
        or len(set(engines)) != len(engines)
    ):
        raise ValueError(
            "Select at least two distinct supported frameworks."
        )

    if order not in ("normal", "reverse", "random"):
        raise ValueError(
            "Invalid execution order."
        )

    if "langflow" in engines:

        if not is_langflow_enabled():
            raise ValueError(
                "Langflow integration is disabled."
            )

        if not is_langflow_benchmark_enabled():
            raise ValueError(
                "Langflow benchmarking is disabled."
            )



def run_comparison(question, owner_sub, provider="ollama", reverse_order=False,
                   engines=None, order=None):
    selected = (
        DEFAULT_BENCHMARK_ENGINES
        if engines is None
        else engines
    )
    order = ("reverse" if reverse_order else "normal") if order is None else order
    validate_selection(selected, order)
    selected = [e for e in BENCHMARK_ENGINES if e in selected]
    if order == "reverse":
        selected.reverse()
    elif order == "random":
        random.shuffle(selected)
    return {"question": question, "provider": provider, "execution_order": selected,
            "results": [run_benchmark(question, owner_sub, e, provider) for e in selected]}
