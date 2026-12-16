
import os
import math
import logging
from core.ai_resources import local_call, read_timeout
from typing import Any

from knowledge.document_scope import (
    apply_document_scope,
)
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_core.embeddings import Embeddings

from langchain_ollama import OllamaEmbeddings
from langchain_openai import OpenAIEmbeddings

from pgvector.django import CosineDistance

from knowledge.models import KnowledgeChunk
from knowledge.embeddings import config
from knowledge.retrieval_security import validate_query, validate_vector, validate_search_options
from config.secret_manager import get_openai_api_key


logger = logging.getLogger(__name__)


class LangChainRAGError(Exception):
    """LangChain retrieval error."""
    pass


def get_embedding_model() -> Embeddings:
    """Use the existing knowledge embedding configuration."""

    provider, model = config()

    if provider == "ollama":

        return OllamaEmbeddings(
            model=model,
            base_url=os.getenv(
                "OLLAMA_BASE_URL",
                "http://host.docker.internal:11434"
            ).rstrip("/"),
            client_kwargs={"timeout": read_timeout(120)}
        )

    if provider == "openai":

        key = get_openai_api_key()

        if not key:
            raise LangChainRAGError(
                "OpenAI secret is not configured."
            )

        return OpenAIEmbeddings(
            model=model,
            api_key=key, max_retries=0, request_timeout=120
        )

    raise LangChainRAGError(
        "Unsupported embedding provider."
    )


def embed_query(query: str) -> list[float]:
    """Convert a search question into an embedding."""

    try:
        query = validate_query(query)
    except ValueError as exc:
        raise LangChainRAGError(str(exc)) from None

    try:

        embeddings = get_embedding_model()

        with local_call(config()[0]):
            vector = embeddings.embed_query(query.strip())

        return validate_vector(vector)

    except LangChainRAGError:
        raise

    except Exception as exc:

        logger.warning(
            "LangChain embedding failed: %s",
            type(exc).__name__
        )

        raise LangChainRAGError(
            "Unable to generate query embedding."
        ) from None


class DjangoPGVectorRetriever(BaseRetriever):
    """LangChain retriever for the existing Django database."""

    owner_sub: str
    top_k: int = 2
    min_similarity: float = 0.15

    document_ids: Any = None

    def _get_relevant_documents(
        self,
        query: str,
    ) -> list[Document]:

        if not self.owner_sub:
            raise LangChainRAGError(
                "Document owner is required."
            )

        try:
            query = validate_query(query)
            validate_search_options(self.top_k, self.min_similarity)
        except ValueError as exc:
            raise LangChainRAGError(str(exc)) from None
        provider, model = config()
        scope = tuple(self.document_ids) if isinstance(self.document_ids, (list, tuple)) else self.document_ids

        # Security: validate ownership and optional document scope.
        base = apply_document_scope(
            queryset=KnowledgeChunk.objects.all(),
            owner_sub=self.owner_sub,
            document_ids=scope,
            provider=provider,
            model=model,
        )

        from ai_frameworks.langgraph_agent.performance import cached_embedding, measured
        with measured('scope_query_ms'):
            exists = base.exists()
        if not exists:
            return []

        vector = cached_embedding(query, provider, model,
                                  os.getenv('OLLAMA_BASE_URL', 'http://host.docker.internal:11434').rstrip('/'),
                                  embed_query)
        try:
            vector = validate_vector(vector)
        except ValueError as exc:
            raise LangChainRAGError(str(exc)) from None

        with measured('vector_query_ms'):
            chunks = list(
                base.select_related("document")
                .only("id", "document_id", "index", "page", "text", "document__filename")
                .annotate(
                    distance=CosineDistance(
                        "embedding",
                        vector
                    )
                )
                .order_by("distance", "pk")[
                    :self.top_k
                ]
            )

        documents = []

        for chunk in chunks:

            if chunk.distance is None:
                continue

            similarity = 1 - float(chunk.distance)

            if not math.isfinite(similarity):
                continue

            if similarity < self.min_similarity:
                continue

            documents.append(
                Document(
                    page_content=chunk.text,
                    metadata={
                        "document_id": chunk.document_id,
                        "filename": chunk.document.filename,
                        "page": chunk.page,
                        "chunk_index": chunk.index,
                        "similarity": round(
                            similarity, 4
                        ),
                    },
                )
            )

        return documents



def retrieve_documents(
    question: str,
    owner_sub: str,
    *,
    document_ids=None,
) -> list[Document]:
    """Retrieve LangChain Document objects."""

    scope_kwargs = (
        {}
        if document_ids is None
        else {"document_ids": document_ids}
    )

    retriever = DjangoPGVectorRetriever(
        owner_sub=owner_sub,
        top_k=int(
            os.getenv("RAG_TOP_K", "2")
        ),
        min_similarity=float(
            os.getenv(
                "RAG_MIN_SIMILARITY", "0.15"
            )
        ),
        **scope_kwargs,
    )

    return retriever.invoke(question)



def documents_to_passages(
    documents: list[Document],
) -> list[dict]:
    """Convert LangChain documents to existing passage format."""

    return [
        {
            "document_id": doc.metadata["document_id"],
            "filename": doc.metadata["filename"],
            "page": doc.metadata["page"],
            "chunk_index": doc.metadata["chunk_index"],
            "text": doc.page_content,
            "similarity": doc.metadata["similarity"],
        }
        for doc in documents
    ]



def retrieve_passages(
    question: str,
    owner_sub: str,
    *,
    document_ids=None,
) -> list[dict]:
    """Retrieve passages compatible with existing chat views."""

    scope_kwargs = (
        {}
        if document_ids is None
        else {"document_ids": document_ids}
    )

    documents = retrieve_documents(
        question,
        owner_sub,
        **scope_kwargs,
    )

    return documents_to_passages(documents)
