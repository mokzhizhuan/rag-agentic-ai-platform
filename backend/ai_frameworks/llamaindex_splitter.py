
import os

from llama_index.core.node_parser import SentenceSplitter

from .langchain_splitter import clean_document_text


def get_text_splitter():
    """Initialize the configurable LlamaIndex sentence splitter."""

    chunk_size = int(
        os.getenv("RAG_LLAMAINDEX_CHUNK_SIZE", "192")
    )

    chunk_overlap = int(
        os.getenv("RAG_LLAMAINDEX_CHUNK_OVERLAP", "32")
    )

    if chunk_size <= 0:
        raise ValueError(
            "LlamaIndex chunk size must be positive."
        )

    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError(
            "LlamaIndex chunk overlap must be smaller than chunk size."
        )

    return SentenceSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )


def split_text_llamaindex(text: str) -> list[str]:
    """Clean and split extracted document text using LlamaIndex."""

    cleaned = clean_document_text(text)

    if not cleaned:
        return []

    splitter = get_text_splitter()

    return [
        chunk.strip()
        for chunk in splitter.split_text(cleaned)
        if chunk.strip()
    ]
