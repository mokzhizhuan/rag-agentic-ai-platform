"""Hybrid search over the existing owner-scoped candidate source."""
import re
import unicodedata
from math import sqrt

from .rank_fusion import fuse_candidates
from .reranking import rerank_passages, validate_options


def features(text):
    normalized = unicodedata.normalize("NFKC", text[:20000]).casefold()
    tokens = re.findall(r"[一-鿿ぁ-ヿ가-힣]+|[a-z0-9]+", normalized)
    result = set()
    for token in tokens:
        if token.isascii() or len(token) == 1:
            result.add(token)
        else:
            result.update(token[i:i+2] for i in range(len(token)-1))
    return result


def rank_pool(question, pool, *, top_k=2, weight=0.75):
    """Return comparable rankings without repeating embedding or SQL calls."""
    validate_options(top_k, weight)
    fused = fuse_candidates(pool, top_k=120)
    ranked = rerank_passages(question, fused, top_k=120)
    query = features(question)
    pending = []
    for row in ranked:
        terms = features(row["text"])
        coverage = len(terms & query) / max(1, len(query))
        relevance = 0.65 * row["rerank_score"] + 0.35 * coverage
        pending.append([row, terms, relevance, 0.0])
    selected = []
    while pending and len(selected) < top_k:
        def objective(item):
            return weight * item[2] - (1 - weight) * item[3]

        best = max(pending, key=objective)
        pending.remove(best)
        row, terms, relevance, penalty = best
        selected.append(dict(row, selection_rank=len(selected)+1,
                             relevance=relevance, redundancy=penalty,
                             selection_score=objective(best)))
        for item in pending:
            other = item[1]
            overlap = len(terms & other) / sqrt(max(1, len(terms)*len(other)))
            item[3] = max(item[3], overlap)
    return {"fused": fused[:top_k], "reranked": ranked[:top_k], "advanced": selected}


def search(question, owner_sub, *, document_ids=None, metadata_filters=None,
           top_k=2, weight=0.75):
    from .hybrid import retrieve_candidates

    validate_options(top_k, weight)
    if top_k > 20:
        raise ValueError("Maximum top_k is 20")
    pool = retrieve_candidates(question, owner_sub, document_ids=document_ids,
                               metadata_filters=metadata_filters,
                               candidate_limit=20, min_similarity=0.15)
    return rank_pool(question, pool, top_k=top_k, weight=weight)


def multilingual_search(question, owner_sub, *, translations=(), document_ids=None,
                        metadata_filters=None, top_k=2):
    """Fuse original and caller-supplied translations using identical scopes."""
    if not isinstance(translations, (list, tuple)) or len(translations) > 3:
        raise ValueError("Supply up to three translations")
    queries = [question, *translations]
    if any(not isinstance(q, str) or not 2 <= len(q.strip()) <= 1000 for q in queries):
        raise ValueError("Invalid query")
    if type(top_k) is not int or not 1 <= top_k <= 20:
        raise ValueError("Invalid top_k")
    scores, rows = {}, {}
    for query in dict.fromkeys(q.strip() for q in queries):
        hits = search(query, owner_sub, document_ids=document_ids,
                      metadata_filters=metadata_filters, top_k=20)["advanced"]
        for rank, hit in enumerate(hits, 1):
            pk = hit["chunk_id"]
            rows.setdefault(pk, hit)
            scores[pk] = scores.get(pk, 0) + 1 / (60 + rank)
    ordered = sorted(scores, key=lambda pk: (-scores[pk], pk))
    return [dict(rows[pk], multilingual_score=scores[pk], multilingual_rank=i)
            for i, pk in enumerate(ordered[:top_k], 1)]
