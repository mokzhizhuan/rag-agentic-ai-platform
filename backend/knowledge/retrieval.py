
import math
import os

from pgvector.django import CosineDistance

from .passage_diversity import diversify
from .models import KnowledgeChunk
from .embeddings import embed, config
from .document_scope import (
    DocumentScopeError,
    apply_document_scope,
)

class RetrievalError(Exception):
    """Controlled knowledge retrieval error."""


def retrieve_passages(
    question: str,
    owner_sub: str,
    *,
    document_ids=None,
) -> list[dict]:
    """Retrieve relevant passages for one authenticated owner."""

    # 1. Validate document ownership.
    if not isinstance(owner_sub, str) or not owner_sub.strip():
        raise RetrievalError(
            "Document owner is required."
        )

    # 2. Validate the question.
    if not isinstance(question, str):
        raise RetrievalError(
            "Question must be text."
        )

    question = question.strip()

    if not 2 <= len(question) <= 1000:
        raise RetrievalError(
            "Question must contain 2-1000 characters."
        )

    # 3. Read the configured embedding model.
    provider, model = config()

    # This initial integration is local-only.
    if provider != "ollama":
        raise RetrievalError(
            "Langflow RAG requires local Ollama embeddings."
        )

    # 4. Validate retrieval settings.
    try:
        top_k = int(
            os.getenv("RAG_TOP_K", "2")
        )

        threshold = float(
            os.getenv("RAG_MIN_SIMILARITY", "0.15")
        )

    except (ValueError, TypeError):
        raise RetrievalError(
            "Invalid retrieval configuration."
        ) from None

    if not 1 <= top_k <= 20:
        raise RetrievalError(
            "RAG_TOP_K must be between 1 and 20."
        )

    if not math.isfinite(threshold):
        raise RetrievalError(
            "Invalid similarity threshold."
        )

    if not -1 <= threshold <= 1:
        raise RetrievalError(
            "Similarity threshold must be between -1 and 1."
        )

    try:

        base = apply_document_scope(
            queryset=KnowledgeChunk.objects.all(),
            owner_sub=owner_sub,
            document_ids=document_ids,
            provider=provider,
            model=model,
        )

    except DocumentScopeError as exc:

        raise RetrievalError(
            str(exc)
        ) from None

    # Do not generate embeddings when the owner has
    # no eligible indexed documents.
    if not base.exists():
        return []

    # 6. Generate the query embedding.
    try:
        vector = embed([question])[0]

        if len(vector) == 0:
            raise ValueError("Empty embedding.")

        if not all(math.isfinite(x) for x in vector):
            raise ValueError("Invalid embedding.")

        if not any(x != 0 for x in vector):
            raise ValueError("Zero embedding.")

    except Exception:
        raise RetrievalError(
            "Unable to generate query embedding."
        ) from None

    # 7. Search the authorized vector collection.
    try:
        use_mmr = os.getenv("RAG_PASSAGE_MMR", "0") == "1" and top_k > 1
        pool_size = min(60, 4 * top_k) if use_mmr else top_k
        chunks = list(
            base.select_related("document")
            .annotate(
                distance=CosineDistance(
                    "embedding",
                    vector,
                )
            )
            .order_by("distance", "pk")[:pool_size]
        )
        if use_mmr:
            chunks = diversify(chunks, top_k, threshold)

    except Exception:
        raise RetrievalError(
            "Unable to retrieve document passages."
        ) from None

    # 8. Apply the minimum similarity threshold.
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
