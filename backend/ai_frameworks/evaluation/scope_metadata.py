
"""Validate and propagate evaluation retrieval metadata."""

import hashlib
import json
import re

from copy import deepcopy


OWNER_WIDE_PROFILE = "owner-wide-v1"

DOCUMENT_SCOPED_PROFILE = "document-scoped-v1"

LEGACY_PROFILE = "legacy-unspecified-v1"


SCOPE_FIELDS = (
    "retrieval_scope_profile",
    "embedding_provider",
    "embedding_model",
    "scope_document_ids",
    "dataset_documents",
    "dataset_sha256",
)


EXPECTED_FILENAMES = (
    "langchain-test.txt",
    "llamaindex-integration-test.txt",
)


def is_sha256(value):

    return (
        isinstance(value, str)
        and re.fullmatch(
            r"[a-f0-9]{64}",
            value,
        ) is not None
    )


def canonical_sha256(value):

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


def legacy_metadata():

    return {
        "retrieval_scope_profile": LEGACY_PROFILE,
        "embedding_provider": None,
        "embedding_model": None,
        "scope_document_ids": None,
        "dataset_documents": [],
        "dataset_sha256": None,
    }


def validate_scope_metadata(metadata):

    if not isinstance(metadata, dict):

        raise ValueError(
            "Invalid retrieval metadata."
        )

    if set(metadata) != set(SCOPE_FIELDS):

        raise ValueError(
            "Incomplete or unexpected scope metadata."
        )

    profile = metadata["retrieval_scope_profile"]

    if profile == LEGACY_PROFILE:

        if metadata != legacy_metadata():

            raise ValueError(
                "Invalid legacy scope metadata."
            )

        return deepcopy(metadata)

    if profile not in (
        OWNER_WIDE_PROFILE,
        DOCUMENT_SCOPED_PROFILE,
    ):

        raise ValueError(
            "Unsupported retrieval scope profile."
        )

    provider = metadata["embedding_provider"]
    model = metadata["embedding_model"]

    if provider != "ollama":

        raise ValueError(
            "Invalid retrieval embedding provider."
        )

    if not isinstance(model, str) or not model.strip():

        raise ValueError(
            "Invalid retrieval embedding model."
        )

    ids = metadata["scope_document_ids"]
    documents = metadata["dataset_documents"]
    fingerprint = metadata["dataset_sha256"]

    if profile == OWNER_WIDE_PROFILE:

        if (
            ids is not None
            or documents != []
            or fingerprint is not None
        ):

            raise ValueError(
                "Invalid owner-wide scope metadata."
            )

        return deepcopy(metadata)

    # Controlled document scope.

    if (
        not isinstance(ids, list)
        or len(ids) != len(EXPECTED_FILENAMES)
        or any(
            type(value) is not int or value <= 0
            for value in ids
        )
        or len(set(ids)) != len(ids)
    ):

        raise ValueError(
            "Invalid evaluation document IDs."
        )

    if (
        not isinstance(documents, list)
        or len(documents) != len(EXPECTED_FILENAMES)
    ):

        raise ValueError(
            "Invalid evaluation dataset documents."
        )

    for document, filename in zip(
        documents,
        EXPECTED_FILENAMES,
    ):

        if (
            not isinstance(document, dict)
            or set(document) != {
                "filename",
                "chunk_count",
                "content_sha256",
            }
        ):

            raise ValueError(
                "Invalid dataset document metadata."
            )

        actual_filename = document["filename"]

        if (
            not isinstance(actual_filename, str)
            or actual_filename.casefold()
            != filename.casefold()
        ):

            raise ValueError(
                "Unexpected evaluation filename."
            )

        count = document["chunk_count"]

        if type(count) is not int or count <= 0:

            raise ValueError(
                "Invalid dataset chunk count."
            )

        if not is_sha256(
            document["content_sha256"]
        ):

            raise ValueError(
                "Invalid document fingerprint."
            )

    expected_fingerprint = canonical_sha256({
        "dataset_documents": documents,
        "embedding_provider": provider,
        "embedding_model": model,
    })

    if (
        not is_sha256(fingerprint)
        or fingerprint != expected_fingerprint
    ):

        raise ValueError(
            "Dataset fingerprint mismatch."
        )

    return deepcopy(metadata)


def extract_scope_metadata(record):

    present = [
        field
        for field in SCOPE_FIELDS
        if field in record
    ]

    # Captures produced before scope integration.
    if not present:

        return legacy_metadata()

    if len(present) != len(SCOPE_FIELDS):

        raise ValueError(
            "Partial retrieval scope metadata."
        )

    return validate_scope_metadata({
        field: record[field]
        for field in SCOPE_FIELDS
    })


def validate_capture_scope(record):

    metadata = extract_scope_metadata(record)

    if metadata["retrieval_scope_profile"] == (
        DOCUMENT_SCOPED_PROFILE
    ):

        allowed = set(
            metadata["scope_document_ids"]
        )

        for source in record["sources"]:

            document_id = source.get("document_id")

            if (
                type(document_id) is not int
                or document_id not in allowed
            ):

                raise ValueError(
                    "Captured source violates "
                    "evaluation document scope."
                )

    return metadata


def scope_identity(metadata):

    metadata = validate_scope_metadata(metadata)

    return canonical_sha256(metadata)

def get_result_scope_metadata(record):
    """Read downstream evaluation metadata safely."""

    if "retrieval_metadata" not in record:
        return legacy_metadata()

    return validate_scope_metadata(
        record["retrieval_metadata"]
    )