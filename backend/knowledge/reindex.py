"""Re-embed existing passages after the embedding model changes.

Passages, page numbers and graph links are kept; only vectors are replaced. New
vectors are computed first and swapped in one transaction, so a failure leaves
the document searchable with its previous model settings.
"""
from django.db import transaction
from django.db.models import Q

from .embeddings import config, embed
from .models import KnowledgeChunk, KnowledgeDocument

BATCH = 12


def outdated(owner_sub=None):
    """Ready documents whose vectors the configured model cannot search."""
    provider, model = config()
    rows = KnowledgeDocument.objects.filter(status="ready").filter(
        ~Q(embedding_provider=provider) | ~Q(embedding_model=model))
    return rows if owner_sub is None else rows.filter(owner_sub=owner_sub)


def reindex_next(owner_sub=None, after=0):
    """Update the oldest outdated document. Returns its id, or None when nothing is left."""
    provider, model = config()
    doc = outdated(owner_sub).filter(pk__gt=after).order_by("pk").first()
    if doc is None:
        return None
    chunks = list(doc.chunks.order_by("index").only("pk", "text"))
    for start in range(0, len(chunks), BATCH):
        batch = chunks[start:start + BATCH]
        for chunk, vector in zip(batch, embed([c.text for c in batch]), strict=True):
            chunk.embedding = vector
    with transaction.atomic():
        # Skip the swap if the document was deleted or updated while embedding ran.
        current = outdated(owner_sub).select_for_update().filter(pk=doc.pk).first()
        if current is not None:
            KnowledgeChunk.objects.bulk_update(chunks, ["embedding"], batch_size=100)
            current.embedding_provider, current.embedding_model = provider, model
            current.save(update_fields=["embedding_provider", "embedding_model"])
    return doc.pk
