"""Sequential, bounded multi-query retrieval over the owner-scoped hybrid engine."""
import math
from fractions import Fraction

from .adaptive_top_k import select_adaptive, validate_adaptive
from .query_processing import plan_queries
from .reranking import rerank_passages, validate_options


def merge_query_rankings(rankings, *, rank_constant=60):
    """Fuse per-query RRF rankings; preserve first-hit evidence and diagnostics."""
    if type(rank_constant) is not int or not 1 <= rank_constant <= 1000:
        raise ValueError('Invalid rank constant.')
    if len(rankings) > 5 or sum(map(len, rankings)) > 120:
        raise ValueError('Candidate budget exceeded.')
    evidence, scores, hits = {}, {}, {}
    identity = ('document_id', 'filename', 'page', 'chunk_index', 'text')
    for query_index, rows in enumerate(rankings, 1):
        seen = set()
        for rank, row in enumerate(rows, 1):
            pk = row['chunk_id']
            if pk in seen:
                raise ValueError('Duplicate evidence within query ranking.')
            seen.add(pk)
            if pk in evidence and any(evidence[pk].get(key) != row.get(key) for key in (*identity, 'chunk_metadata')):
                raise ValueError('Inconsistent evidence across queries.')
            evidence.setdefault(pk, dict(row))
            scores[pk] = scores.get(pk, Fraction(0)) + Fraction(1, rank_constant + rank)
            hits.setdefault(pk, []).append({'query_index': query_index, 'rank': rank})
    ordered = sorted(scores, key=lambda pk: (-scores[pk], pk))
    result = []
    for rank, pk in enumerate(ordered, 1):
        row = evidence[pk]
        # These original scores describe the first matching query, not the aggregate.
        first = {key: row.pop(key, None) for key in
                 ('similarity', 'keyword_score', 'semantic_rank', 'keyword_rank', 'rrf_score', 'fused_rank')}
        result.append(dict(row, first_hit=first, query_hits=hits[pk],
                           rrf_score=float(scores[pk]), fused_rank=rank))
    return result


def retrieve_multi_query(question, owner_sub, *, document_ids=None, metadata_filters=None,
                         max_queries=3, candidate_limit=20, min_similarity=0.15,
                         rank_constant=60, top_k=8, relevance_weight=0.5,
                         rewrite=True, decompose=True, adaptive=False, min_k=2, score_gap=0.15):
    """Execute the original query first; abort on retrieval failure, never widen scope."""
    from .hybrid import retrieve_fused
    from .metadata_filters import normalize_filters
    from .retrieval import RetrievalError

    try:
        metadata_filters = normalize_filters(metadata_filters)
        validate_options(top_k, relevance_weight)
        validate_adaptive(adaptive, min_k, top_k, score_gap)
        merge_query_rankings([], rank_constant=rank_constant)
        if type(candidate_limit) is not int or not 1 <= candidate_limit <= 60:
            raise ValueError('Invalid candidate limit.')
        if (type(min_similarity) not in (int, float) or not math.isfinite(min_similarity)
                or not -1 <= min_similarity <= 1):
            raise ValueError('Invalid similarity threshold.')
        if type(max_queries) is not int or not 1 <= max_queries <= 5:
            raise ValueError('Invalid query budget.')
        if 2 * candidate_limit * max_queries > 120:
            raise ValueError('Maximum raw candidate budget is 120.')
        plan = plan_queries(question, max_queries=max_queries, rewrite=rewrite,
                            decompose=decompose)
        if not isinstance(owner_sub, str) or not owner_sub.strip():
            raise ValueError('Document owner is required.')
        if document_ids is not None:
            if not isinstance(document_ids, (list, tuple)):
                raise ValueError('Invalid document scope.')
            document_ids = tuple(document_ids)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    rankings, diagnostics = [], []
    for i, query in enumerate(plan['queries'], 1):
        result = retrieve_fused(query, owner_sub, document_ids=document_ids, metadata_filters=metadata_filters,
                                candidate_limit=candidate_limit, min_similarity=min_similarity,
                                rank_constant=rank_constant, top_k=2 * candidate_limit)
        rankings.append(result['passages'])
        diagnostics.append({'query_index': i, 'semantic_count': result['semantic_count'],
                            'keyword_count': result['keyword_count'],
                            'candidate_count': result['candidate_count']})
    try:
        merged = merge_query_rankings(rankings, rank_constant=rank_constant)
        passages = rerank_passages(plan['original_query'], merged, top_k=top_k,
                                   relevance_weight=relevance_weight)
        selection = None
        if adaptive:
            passages, selection = select_adaptive(plan['original_query'], passages,
                query_count=plan['query_count'], min_k=min_k, top_k=top_k, score_gap=score_gap)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    return {'passages': passages, 'query_plan': plan, 'query_diagnostics': diagnostics,
            'raw_candidate_count': sum(d['semantic_count'] + d['keyword_count'] for d in diagnostics),
            'candidate_count': len(merged), 'selected_count': len(passages),
            'rank_constant': rank_constant, 'relevance_weight': relevance_weight,
            'metadata_filters': metadata_filters, 'retriever': 'multi-query-v1',
            **({'adaptive_selection': selection} if adaptive else {})}
