
import os
import re

from langchain_text_splitters import (
    RecursiveCharacterTextSplitter,
)


def clean_document_text(text: str) -> str:
    """Clean unnecessary formatting while preserving paragraphs."""

    if not text:
        return ""

    # Normalize line endings.
    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")

    # Remove decorative separator lines.
    text = re.sub(
        r"(?m)^[ \t]*[=\-_*]{8,}[ \t]*$",
        "",
        text,
    )

    # Remove long equals-sign separators around headings.
    text = re.sub(
        r"={8,}",
        "\n",
        text,
    )

    # Normalize excessive horizontal whitespace.
    text = re.sub(
        r"[ \t]+",
        " ",
        text,
    )

    # Preserve paragraph boundaries.
    text = re.sub(
        r"\n{3,}",
        "\n\n",
        text,
    )

    return text.strip()


def get_text_splitter():
    """Initialize a configurable LangChain text splitter."""

    chunk_size = int(
        os.getenv("RAG_CHUNK_SIZE", "1000")
    )

    chunk_overlap = int(
        os.getenv("RAG_CHUNK_OVERLAP", "160")
    )

    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError(
            "Chunk overlap must be smaller than chunk size."
        )

    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=len,
        separators=[
            "\n\n",
            "\n",
            ". ",
            "; ",
            " ",
            "",
        ],
        keep_separator=True,
        is_separator_regex=False,
    )


def split_text_langchain(text: str) -> list[str]:
    """Clean and split extracted document text."""

    cleaned = clean_document_text(text)

    if not cleaned:
        return []

    splitter = get_text_splitter()

    return [
        chunk.strip()
        for chunk in splitter.split_text(cleaned)
        if chunk.strip()
    ]
