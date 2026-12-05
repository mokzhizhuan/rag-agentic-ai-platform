
import hashlib
import json
import os

from knowledge.models import (
    KnowledgeDocument,
    KnowledgeChunk,
)

from knowledge.embeddings import config

from knowledge.document_scope import (
    validate_document_scope,
)


OWNER_WIDE_PROFILE = "owner-wide-v1"

DOCUMENT_SCOPED_PROFILE = "document-scoped-v1"

SUPPORTED_SCOPE_PROFILES = (
    OWNER_WIDE_PROFILE,
    DOCUMENT_SCOPED_PROFILE,
)

EVALUATION_FILENAMES = (
    "langchain-test.txt",
    "llamaindex-integration-test.txt",
)


class EvaluationScopeError(ValueError):
    """Invalid or unavailable evaluation dataset."""


def canonical_sha256(value):
    """Fingerprint deterministic JSON content."""

    canonical = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )

    return hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()


def get_scope_profile():
    """Read the internal evaluation scope configuration."""

    profile = os.getenv(
        "RAG_CAPTURE_SCOPE",
        OWNER_WIDE_PROFILE,
    ).strip()

    if profile not in SUPPORTED_SCOPE_PROFILES:
        raise EvaluationScopeError(
            "Unsupported evaluation scope profile."
        )

    return profile


def resolve_evaluation_scope(owner_sub):
    """Resolve the evaluation dataset for one owner."""

    if not isinstance(owner_sub, str) or not owner_sub.strip():
        raise EvaluationScopeError(
            "Evaluation owner is required."
        )

    profile = get_scope_profile()

    provider, model = config()

    if provider != "ollama":
        raise EvaluationScopeError(
            "Evaluation requires local Ollama embeddings."
        )

    metadata = {
        "retrieval_scope_profile": profile,
        "embedding_provider": provider,
        "embedding_model": model,
        "scope_document_ids": None,
        "dataset_documents": [],
        "dataset_sha256": None,
    }

    # Preserve existing owner-wide evaluation.
    if profile == OWNER_WIDE_PROFILE:
        return None, metadata

    documents = []

    for filename in EVALUATION_FILENAMES:

        matches = list(
            KnowledgeDocument.objects.filter(
                owner_sub=owner_sub,
                filename__iexact=filename,
                status="ready",
            ).order_by("pk")[:2]
        )

        if len(matches) != 1:
            raise EvaluationScopeError(
                "Expected exactly one ready evaluation "
                f"document: {filename}"
            )

        documents.append(matches[0])

    document_ids = [
        document.pk
        for document in documents
    ]

    # Validate owner, status and embedding compatibility.
    validate_document_scope(
        owner_sub=owner_sub,
        document_ids=document_ids,
        provider=provider,
        model=model,
    )

    dataset_documents = []

    for document in documents:

        chunks = list(
            KnowledgeChunk.objects.filter(
                document_id=document.pk,
            ).order_by("index").values(
                "index",
                "page",
                "text",
            )
        )

        if not chunks:
            raise EvaluationScopeError(
                "Evaluation document has no indexed chunks: "
                f"{document.filename}"
            )

        if len(chunks) != document.chunk_count:
            raise EvaluationScopeError(
                "Evaluation document chunk count mismatch."
            )

        dataset_documents.append({
            "filename": document.filename,
            "chunk_count": len(chunks),
            "content_sha256": canonical_sha256(chunks),
        })

    # Exclude database IDs from the portable dataset hash.
    fingerprint_input = {
        "dataset_documents": dataset_documents,
        "embedding_provider": provider,
        "embedding_model": model,
    }

    metadata.update({
        "scope_document_ids": document_ids,
        "dataset_documents": dataset_documents,
        "dataset_sha256": canonical_sha256(
            fingerprint_input
        ),
    })

    return document_ids, metadata
