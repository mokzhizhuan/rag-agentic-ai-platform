"""Persistent, owner-scoped entity graph with bounded multi-hop retrieval.

Chunks are nodes; two chunks are linked when they mention the same specific
entity. A link shows shared vocabulary, not a verified factual relationship.
"""
from math import log
from time import perf_counter

from django.db import transaction
from django.db.models import Count, Q

from . import ml_search
from .bm25 import tokenize
from .document_scope import DocumentScopeError, apply_document_scope
from .embeddings import config
from .entity_extraction import mentions
from .evidence_graph import decompose
from .metadata_filters import apply_metadata_filters, normalize_filters
from .models import KnowledgeChunk, KnowledgeDocument, KnowledgeGraphIndex, KnowledgeMention
from .retrieval import RetrievalError

VERSION = 2             # Raise when extraction changes; older indexes are rebuilt on use.
MAX_INDEX_ON_READ = 20
MAX_EXPANSION = 60      # New chunks examined per hop.
DECAY = 0.7
MIN_SEED = 0.2          # Relevance below this is treated as noise, not a starting point.


def _authorized(owner_sub, document_ids, metadata_filters=None):
    try:
        base = apply_document_scope(KnowledgeChunk.objects.all(), owner_sub, document_ids, *config())
        return apply_metadata_filters(base, normalize_filters(metadata_filters))
    except (DocumentScopeError, ValueError) as exc:
        raise RetrievalError(str(exc)) from None


def _pending(owner_sub, document_ids):
    ids = _authorized(owner_sub, document_ids).order_by().values("document_id").distinct()
    return KnowledgeDocument.objects.filter(pk__in=ids).exclude(graph_index__version=VERSION).order_by("pk")


def _index(document_id):
    with transaction.atomic():
        document = KnowledgeDocument.objects.select_for_update().filter(pk=document_id, status="ready").first()
        if document is None or KnowledgeGraphIndex.objects.filter(document=document, version=VERSION).exists():
            return 0
        KnowledgeMention.objects.filter(document=document).delete()
        KnowledgeMention.objects.bulk_create([
            KnowledgeMention(document=document, chunk_id=pk, **mention)
            for pk, text in document.chunks.values_list("pk", "text")
            for mention in mentions(text)], batch_size=1000)
        KnowledgeGraphIndex.objects.update_or_create(document=document, defaults={"version": VERSION})
        return 1


def ensure_index(owner_sub, document_ids=None, limit=None):
    """Index missing documents once and return how many were processed."""
    pending = list(_pending(owner_sub, document_ids).values_list("pk", flat=True)[:limit and limit + 1])
    if limit and len(pending) > limit:
        raise RetrievalError("Too many documents need graph indexing. Run manage.py index_graph first.")
    return sum(_index(pk) for pk in pending)


def _aliases(base, keys):
    """Other names for these keys, as written in documents in scope.

    A name that documents equate with two different things is ambiguous and is
    not followed.
    """
    pairs = set(KnowledgeMention.objects.filter(Q(key__in=keys) | Q(alias_of__in=keys), chunk__in=base)
                .exclude(alias_of="").values_list("key", "alias_of"))
    names = {}
    for alias, _ in KnowledgeMention.objects.filter(key__in={a for a, _ in pairs}, chunk__in=base).exclude(
            alias_of="").values_list("key", "alias_of").distinct():
        names[alias] = names.get(alias, 0) + 1
    result = {}
    for alias, name in pairs:
        if names[alias] == 1:
            result.setdefault(alias, set()).add(name)
            result.setdefault(name, set()).add(alias)
    return {key: result[key] for key in keys if key in result}, sorted(a for a, count in names.items() if count > 1)


def _specific_entities(base, chunk_ids):
    """Entities on these chunks that are rare enough in scope to be meaningful."""
    documents = base.order_by().values("document_id").distinct().count()
    mentions = list(KnowledgeMention.objects.filter(chunk_id__in=chunk_ids)
                    .order_by("chunk_id", "key").values_list("chunk_id", "key", "label"))
    spread = dict(KnowledgeMention.objects.filter(key__in={m[1] for m in mentions}, chunk__in=base)
                  .order_by().values("key").annotate(n=Count("document_id", distinct=True)).values_list("key", "n"))
    limit = max(3, documents // 2)
    result = {}
    for chunk_id, key, label in mentions:
        if key in spread and spread[key] <= limit:
            weight = 1 / (1 + log(max(1, spread[key]))) ** .5
            result.setdefault(key, (label, weight, []))[2].append(chunk_id)
    return result


def retrieve(question, owner_sub, *, document_ids=None, metadata_filters=None, max_hops=2, top_k=6):
    """Search each clause, then follow specific entities to connected evidence."""
    if type(max_hops) is not int or not 1 <= max_hops <= 3:
        raise ValueError("max_hops must be between 1 and 3")
    if type(top_k) is not int or not 1 <= top_k <= 12:
        raise ValueError("top_k must be between 1 and 12")
    start = perf_counter()
    parts = decompose(question)
    base = _authorized(owner_sub, document_ids, metadata_filters)
    if not base.exists():
        return dict(questions=parts, evidence=[], links=[], uncovered=list(range(len(parts))),
                    confidence=0.0, timings={"total": round((perf_counter() - start) * 1000, 2)})
    indexed = ensure_index(owner_sub, document_ids, MAX_INDEX_ON_READ)
    ready = perf_counter()
    if len(parts) > 1:
        ml_search.prime(parts, owner_sub)
    nodes, confidence = {}, []
    for clause, part in enumerate(parts):
        result = ml_search.search(part, owner_sub, document_ids=document_ids,
                                  metadata_filters=metadata_filters, top_k=8)
        confidence.append(result["confidence"])
        for row in result["evidence"]:
            if row["relevance"] < MIN_SEED:
                continue
            node = nodes.setdefault(row["chunk_id"], dict(row, score=0.0, hop=0, path=[], clauses=[]))
            node["clauses"].append(clause)
            node["score"] = max(node["score"], row["relevance"])
    searched = perf_counter()
    links, terms, frontier, ambiguous = {}, set(tokenize(question)), set(nodes), set()
    for hop in range(1, max_hops + 1):
        if not frontier:
            break
        entities = _specific_entities(base, frontier)
        aliases, unclear = _aliases(base, set(entities))
        ambiguous.update(unclear)
        for key, others in aliases.items():
            for other in others - set(entities):
                entities[other] = entities[key]
        connected = list(KnowledgeMention.objects.filter(key__in=entities, chunk__in=base)
                         .order_by("chunk_id", "key").values_list("chunk_id", "key"))
        fresh = {}
        for chunk_id, key in connected:
            label, weight, sources = entities[key]
            for source in sources:
                if source == chunk_id:
                    continue
                links.setdefault((min(source, chunk_id), max(source, chunk_id)), set()).add(label)
                score = nodes[source]["score"] * DECAY * weight
                if chunk_id not in nodes and score > fresh.get(chunk_id, (0,))[0]:
                    fresh[chunk_id] = score, source, label
        chosen = sorted(fresh, key=lambda pk: (-fresh[pk][0], pk))[:MAX_EXPANSION]
        rows = base.select_related("document").in_bulk(chosen)
        for pk in chosen:
            score, source, label = fresh[pk]
            row = rows[pk]
            overlap = len(terms & set(tokenize(row.text))) / max(1, len(terms))
            nodes[pk] = dict(chunk_id=pk, document_id=row.document_id, filename=row.document.filename,
                             page=row.page, chunk_index=row.index, text=row.text,
                             score=score * (.8 + .2 * overlap), hop=hop, clauses=[],
                             path=nodes[source]["path"] + [dict(chunk_id=source, entity=label)])
        frontier = set(chosen)
    selected, covered = [], set()
    while len(selected) < min(top_k, len(nodes)):
        best = max(sorted(set(nodes) - set(selected)),
                   key=lambda pk: (len(set(nodes[pk]["clauses"]) - covered), nodes[pk]["score"]))
        selected.append(best)
        covered.update(nodes[best]["clauses"])
    # A path is only useful if every passage it cites is returned with it.
    kept = [pk for pk in selected if all(step["chunk_id"] in selected for step in nodes[pk]["path"])]
    finished = perf_counter()
    fields = ("chunk_id", "document_id", "filename", "page", "chunk_index", "text",
              "score", "hop", "path", "clauses")
    return dict(
        questions=parts, evidence=[{k: nodes[pk].get(k) for k in fields} for pk in kept],
        links=[dict(left=a, right=b, entities=sorted(names), kind="shared_entity", version=VERSION) for (a, b), names in sorted(links.items())
               if a in kept and b in kept],
        uncovered=[i for i in range(len(parts)) if i not in covered],
        confidence=min(confidence), indexed_documents=indexed, ambiguous=sorted(ambiguous),
        timings=dict(indexing=round((ready - start) * 1000, 2), search=round((searched - ready) * 1000, 2),
                     expansion=round((finished - searched) * 1000, 2), total=round((finished - start) * 1000, 2)))
