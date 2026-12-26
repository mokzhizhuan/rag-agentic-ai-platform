
from .models import KnowledgeDocument


class DocumentScopeError(ValueError):
    """Invalid or unauthorized document scope."""


def validate_document_scope(
    owner_sub,
    document_ids,
    provider,
    model,
):
    """Validate an optional owner-isolated document scope."""

    if not isinstance(owner_sub, str) or not owner_sub.strip():
        raise DocumentScopeError(
            "Document owner is required."
        )

    from connectors.access import enforce
    enforce(owner_sub)
    from core.access import may_read_documents
    if not may_read_documents(owner_sub):
        raise DocumentScopeError("Your account does not have the role to read documents.")

    if document_ids is None:
        return None

    if not isinstance(document_ids, (list, tuple)):
        raise DocumentScopeError(
            "Invalid document scope."
        )

    if not document_ids:
        raise DocumentScopeError(
            "Document scope cannot be empty."
        )

    if any(
        type(document_id) is not int
        or document_id <= 0
        for document_id in document_ids
    ):
        raise DocumentScopeError(
            "Invalid document scope."
        )

    if len(set(document_ids)) != len(document_ids):
        raise DocumentScopeError(
            "Duplicate document IDs are not permitted."
        )

    requested = tuple(document_ids)

    authorized = set(
        KnowledgeDocument.objects.filter(
            pk__in=requested,
            owner_sub=owner_sub,
            status="ready",
            embedding_provider=provider,
            embedding_model=model,
        ).values_list("pk", flat=True)
    )

    if authorized != set(requested):
        raise DocumentScopeError(
            "Document scope contains unavailable documents."
        )

    return requested


def apply_document_scope(
    queryset,
    owner_sub,
    document_ids,
    provider,
    model,
):
    """Restrict a chunk queryset to validated documents."""

    scope = validate_document_scope(
        owner_sub=owner_sub,
        document_ids=document_ids,
        provider=provider,
        model=model,
    )

    queryset = queryset.filter(
        document__owner_sub=owner_sub,
        document__status="ready",
        document__embedding_provider=provider,
        document__embedding_model=model,
    )

    if scope is not None:

        queryset = queryset.filter(
            document_id__in=scope
        )

    return queryset
