
import os
import math
import logging
from core.ai_resources import local_call

from llama_index.core.retrievers import BaseRetriever
from llama_index.core.schema import (
    QueryBundle,
    TextNode,
    NodeWithScore,
    MetadataMode,
)
from llama_index.embeddings.ollama import OllamaEmbedding

from pgvector.django import CosineDistance

from knowledge.models import KnowledgeChunk
from knowledge.embeddings import config
from knowledge.document_scope import apply_document_scope
from knowledge.retrieval_security import validate_query, validate_vector, validate_search_options

logger = logging.getLogger(__name__)


class LlamaIndexRAGError(Exception):
    """LlamaIndex retrieval error."""
    pass


def get_embedding_model():
    """Initialize the existing local embedding model."""

    provider, model = config()

    if provider != "ollama":
        raise LlamaIndexRAGError(
            "LlamaIndex currently supports Ollama embeddings only."
        )

    return OllamaEmbedding(
        model_name=model,
        base_url=os.getenv(
            "OLLAMA_BASE_URL",
            "http://host.docker.internal:11434",
        ).rstrip("/"),
    )


def embed_query(query: str) -> list[float]:
    """Convert a search question into a validated embedding."""

    try:
        query = validate_query(query)
    except ValueError as exc:
        raise LlamaIndexRAGError(str(exc)) from None

    try:
        embeddings = get_embedding_model()

        with local_call():
            vector = embeddings.get_query_embedding(query.strip())

        return validate_vector(vector)

    except LlamaIndexRAGError:
        raise

    except Exception as exc:
        logger.warning(
            "LlamaIndex embedding failed: %s",
            type(exc).__name__,
        )

        raise LlamaIndexRAGError(
            "Unable to generate query embedding."
        ) from None


class DjangoLlamaIndexRetriever(BaseRetriever):
    """LlamaIndex retriever for the existing Django database."""

    def __init__(
        self,
        owner_sub: str,
        top_k: int = 2,
        min_similarity: float = 0.15,
        *,
        document_ids=None,
    ):
        if not isinstance(owner_sub, str) or not owner_sub.strip():
            raise LlamaIndexRAGError(
                "Document owner is required."
            )

        try:
            validate_search_options(top_k, min_similarity)
        except ValueError as exc:
            raise LlamaIndexRAGError(str(exc)) from None

        self.owner_sub = owner_sub
        self.top_k = top_k
        self.min_similarity = min_similarity
        self.document_ids = tuple(document_ids) if isinstance(document_ids, (list, tuple)) else document_ids

        super().__init__()

    def _retrieve(
        self,
        query_bundle: QueryBundle,
    ) -> list[NodeWithScore]:

        query = query_bundle.query_str

        try:
            query = validate_query(query)
            validate_search_options(self.top_k, self.min_similarity)
        except ValueError as exc:
            raise LlamaIndexRAGError(str(exc)) from None

        provider, model = config()

        if provider != "ollama":
            raise LlamaIndexRAGError(
                "LlamaIndex currently supports Ollama embeddings only."
            )

        # Security: validate ownership and optional document scope.
        base = apply_document_scope(
            queryset=KnowledgeChunk.objects.all(),
            owner_sub=self.owner_sub,
            document_ids=self.document_ids,
            provider=provider,
            model=model,
        )

        if not base.exists():
            return []

        try:
            vector = validate_vector(embed_query(query))
        except ValueError as exc:
            raise LlamaIndexRAGError(str(exc)) from None

        try:
            chunks = list(
                base.select_related("document")
                .annotate(
                    distance=CosineDistance(
                        "embedding",
                        vector,
                    )
                )
                .order_by("distance", "pk")[
                    :self.top_k
                ]
            )

        except Exception as exc:
            logger.warning(
                "LlamaIndex database retrieval failed: %s",
                type(exc).__name__,
            )

            raise LlamaIndexRAGError(
                "Unable to retrieve document chunks."
            ) from None

        nodes = []

        for chunk in chunks:

            if chunk.distance is None:
                continue

            similarity = 1 - float(chunk.distance)

            if not math.isfinite(similarity):
                continue

            if similarity < self.min_similarity:
                continue

            node = TextNode(
                id_=f"knowledge-chunk-{chunk.pk}",
                text=chunk.text,
                metadata={
                    "document_id": chunk.document_id,
                    "filename": chunk.document.filename,
                    "page": chunk.page,
                    "chunk_index": chunk.index,
                },
                excluded_embed_metadata_keys=[
                    "document_id",
                    "filename",
                    "page",
                    "chunk_index",
                ],
                excluded_llm_metadata_keys=[
                    "document_id",
                    "filename",
                    "page",
                    "chunk_index",
                ],
            )

            nodes.append(
                NodeWithScore(
                    node=node,
                    score=similarity,
                )
            )

        return nodes



def retrieve_nodes(
    question: str,
    owner_sub: str,
    *,
    document_ids=None,
) -> list[NodeWithScore]:
    """Retrieve LlamaIndex nodes from PostgreSQL."""

    scope_kwargs = (
        {}
        if document_ids is None
        else {"document_ids": document_ids}
    )

    retriever = DjangoLlamaIndexRetriever(
        owner_sub=owner_sub,
        top_k=int(
            os.getenv("RAG_TOP_K", "2")
        ),
        min_similarity=float(
            os.getenv(
                "RAG_MIN_SIMILARITY",
                "0.15",
            )
        ),
        **scope_kwargs,
    )

    return retriever.retrieve(question)



def nodes_to_passages(
    nodes: list[NodeWithScore],
) -> list[dict]:
    """Convert LlamaIndex nodes into the existing passage format."""

    return [
        {
            "document_id": item.node.metadata["document_id"],
            "filename": item.node.metadata["filename"],
            "page": item.node.metadata["page"],
            "chunk_index": item.node.metadata["chunk_index"],
            "text": item.node.get_content(
                metadata_mode=MetadataMode.NONE
            ),
            "similarity": round(float(item.score), 4),
        }

        for item in nodes
        if item.score is not None
    ]



def retrieve_passages(
    question: str,
    owner_sub: str,
    *,
    document_ids=None,
) -> list[dict]:
    """Retrieve passages compatible with the existing chat API."""

    scope_kwargs = (
        {}
        if document_ids is None
        else {"document_ids": document_ids}
    )

    nodes = retrieve_nodes(
        question,
        owner_sub,
        **scope_kwargs,
    )

    return nodes_to_passages(nodes)
