"""Opt-in CPU retrieval: cached embeddings, BM25, rank fusion and neural reranking.

Authorization stays in retrieve_candidates; BM25 only sees its scoped queryset.
"""
import hashlib
import threading
from collections import OrderedDict
from time import perf_counter

from . import bm25, neural_rerank
from .embedding_cache import VectorCache
from .embeddings import config, embed
from .hybrid import retrieve_candidates
from .rank_fusion import fuse_candidates

MAX_CHUNKS = 5000      # Larger scopes use PostgreSQL keyword search instead.
MAX_INDEXES = 4
CANDIDATES = 20
vectors = VectorCache()
_indexes, _lock = OrderedDict(), threading.Lock()


def reset():
    vectors.clear()
    with _lock:
        _indexes.clear()


def _index(base):
    """Reuse an index only for exactly the same chunks. Chunk rows are immutable."""
    ids = list(base.order_by("pk").values_list("pk", flat=True)[:MAX_CHUNKS + 1])
    if len(ids) > MAX_CHUNKS:
        return None
    key = hashlib.sha256(repr(ids).encode()).digest()
    with _lock:
        if key in _indexes:
            _indexes.move_to_end(key)
            return _indexes[key]
    built = bm25.Index(base.filter(pk__in=ids).order_by("pk").values_list("pk", "text"))
    with _lock:
        _indexes[key] = built
        while len(_indexes) > MAX_INDEXES:
            _indexes.popitem(last=False)
    return built


def prime(questions, owner_sub):
    """Embed several clauses with one provider call before searching each one."""
    vectors.get_many(owner_sub, *config(), [q.strip() for q in questions], embed)


def search(question, owner_sub, *, document_ids=None, metadata_filters=None, top_k=6):
    if type(top_k) is not int or not 1 <= top_k <= 20:
        raise ValueError("top_k must be between 1 and 20")
    timings = dict.fromkeys(("embedding", "lexical"), 0.0)
    lexical_source = "bm25"
    start = perf_counter()

    def embedder(texts):
        began = perf_counter()
        try:
            return vectors.get_many(owner_sub, *config(), texts, embed)
        finally:
            timings["embedding"] = perf_counter() - began

    def lexical(base, query, limit):
        nonlocal lexical_source
        began = perf_counter()
        index = _index(base)
        if index is None:
            lexical_source = "postgres"
        hits = index.search(query, limit) if index else None
        timings["lexical"] = perf_counter() - began
        return hits

    pool = retrieve_candidates(question, owner_sub, document_ids=document_ids,
                               metadata_filters=metadata_filters, candidate_limit=CANDIDATES,
                               embedder=embedder, lexical=lexical)
    retrieved = perf_counter()
    model = neural_rerank.cross_encoder() or neural_rerank.default_model()
    ranked = neural_rerank.rerank(question, fuse_candidates(pool, top_k=2*CANDIDATES), model)
    finished = perf_counter()
    timings.update(database=retrieved - start - timings["embedding"] - timings["lexical"],
                   rerank=finished - retrieved, total=finished - start)
    return dict(evidence=ranked[:top_k], confidence=ranked[0]["relevance"] if ranked else 0.0,
                candidate_count=len(ranked), lexical=lexical_source,
                reranker="cross-encoder" if model.source == "cross-encoder" else "neural",
                reranker_source=model.source,
                timings={k: round(v * 1000, 2) for k, v in timings.items()})
