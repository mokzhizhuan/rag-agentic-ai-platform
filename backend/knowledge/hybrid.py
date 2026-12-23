"""Owner-scoped hybrid candidate retrieval; ranking fusion is Phase 12.2."""
import math

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db.models import Case, F, FloatField, Func, IntegerField, Value, When
from pgvector.django import CosineDistance

from .document_scope import apply_document_scope, DocumentScopeError
from .embeddings import config, embed
from .models import KnowledgeChunk
from .retrieval import RetrievalError
from .metadata_filters import normalize_filters, apply_metadata_filters
from .keyword_query import content_terms


def retrieve_candidates(question, owner_sub, *, document_ids=None, metadata_filters=None,
                        candidate_limit=20, min_similarity=0.15, embedder=None, lexical=None):
    """Return separate ranked lists plus a deduplicated candidate union.

    Trusted callers may replace the query embedder, or supply a lexical ranker
    called as lexical(authorized_queryset, question, limit). A ranker returning
    None keeps PostgreSQL keyword search.
    """
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000:
        raise RetrievalError('Question must contain 2-1000 characters.')
    if type(candidate_limit) is not int or not 1 <= candidate_limit <= 60:
        raise RetrievalError('Invalid candidate limit.')
    if (type(min_similarity) not in (int, float)
            or not math.isfinite(min_similarity) or not -1 <= min_similarity <= 1):
        raise RetrievalError('Invalid similarity threshold.')
    question = question.strip()
    try:
        metadata_filters = normalize_filters(metadata_filters)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    provider, model = config()
    try:
        base = apply_document_scope(KnowledgeChunk.objects.all(), owner_sub,
                                    document_ids, provider, model)
    except DocumentScopeError as exc:
        raise RetrievalError(str(exc)) from None
    base = apply_metadata_filters(base, metadata_filters)
    if not base.exists():
        return {'semantic': [], 'keyword': [], 'candidates': []}
    try:
        vector = (embedder or embed)([question])[0]
        if not len(vector) or not all(math.isfinite(x) for x in vector) or not any(vector):
            raise ValueError('Invalid vector')
    except Exception:
        raise RetrievalError('Unable to generate query embedding.') from None
    try:
        # CASE guards distance calculation on legacy mixed-dimension vectors.
        semantic = list(base.annotate(dims=Func(F('embedding'), function='vector_dims',
                    output_field=IntegerField())).annotate(distance=Case(
                    When(dims=len(vector), then=CosineDistance('embedding', vector)),
                    default=Value(None), output_field=FloatField()))
                    .filter(distance__lte=1-min_similarity).order_by('distance', 'pk')
                    .values_list('pk', 'distance')[:candidate_limit])
        query = SearchQuery(question, config='simple', search_type='plain')
        searchable = base.annotate(search=SearchVector('text', config='simple'))
        def keyword_rows(q):
            return list(searchable.filter(search=q).annotate(rank=SearchRank(F('search'), q))
                        .order_by('-rank', 'pk').values_list('pk', 'rank')[:candidate_limit])
        keyword = lexical(base, question, candidate_limit) if lexical else None
        replaced = keyword is not None
        if not replaced:
            keyword = keyword_rows(query)
        if not keyword and not replaced:
            terms = content_terms(question)
            if terms:
                fallback = SearchQuery(terms[0], config='simple', search_type='plain')
                for term in terms[1:]:
                    fallback |= SearchQuery(term, config='simple', search_type='plain')
                keyword = keyword_rows(fallback)
        distances, ranks = dict(semantic), dict(keyword)
        ids = list(dict.fromkeys([*distances, *ranks]))
        rows = base.select_related('document').in_bulk(ids)
        candidates = []
        for pk in ids:
            if pk not in rows:
                continue
            row = rows[pk]
            candidates.append({'chunk_id': pk, 'document_id': row.document_id,
                'filename': row.document.filename, 'page': row.page,
                'chunk_index': row.index, 'text': row.text,
                'chunk_metadata': row.chunk_metadata,
                'similarity': 1-float(distances[pk]) if pk in distances else None,
                'keyword_score': float(ranks[pk]) if pk in ranks else None})
        return {'semantic': [pk for pk in distances if pk in rows],
                'keyword': [pk for pk in ranks if pk in rows], 'candidates': candidates}
    except Exception:
        raise RetrievalError('Unable to retrieve hybrid candidates.') from None


def retrieve_fused(question, owner_sub, *, document_ids=None, metadata_filters=None,
                   candidate_limit=20, min_similarity=0.15,
                   rank_constant=60, top_k=20):
    """Retrieve authorized candidates and return fused evidence and counts."""
    from .rank_fusion import fuse_candidates

    # Reject invalid fusion parameters before database or provider work.
    try:
        fuse_candidates({'semantic': [], 'keyword': [], 'candidates': []},
                        rank_constant=rank_constant, top_k=top_k)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    result = retrieve_candidates(question, owner_sub, document_ids=document_ids, metadata_filters=metadata_filters,
                                 candidate_limit=candidate_limit,
                                 min_similarity=min_similarity)
    try:
        passages = fuse_candidates(result, rank_constant=rank_constant, top_k=top_k)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    return {'passages': passages, 'semantic_count': len(result['semantic']),
            'keyword_count': len(result['keyword']),
            'candidate_count': len(result['candidates']),
            'selected_count': len(passages), 'rank_constant': rank_constant,
            'metadata_filters': normalize_filters(metadata_filters)}


def retrieve_reranked(question, owner_sub, *, document_ids=None, metadata_filters=None,
                      candidate_limit=20, min_similarity=0.15,
                      rank_constant=60, top_k=8, relevance_weight=0.5):
    """Rerank the entire authorized candidate union before final truncation."""
    from .reranking import rerank_passages, validate_options

    try:
        validate_options(top_k, relevance_weight)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    result = retrieve_fused(question, owner_sub, document_ids=document_ids, metadata_filters=metadata_filters,
                            candidate_limit=candidate_limit, min_similarity=min_similarity,
                            rank_constant=rank_constant, top_k=120)
    try:
        passages = rerank_passages(question, result['passages'], top_k=top_k,
                                   relevance_weight=relevance_weight)
    except ValueError as exc:
        raise RetrievalError(str(exc)) from None
    return dict(result, passages=passages, selected_count=len(passages),
                reranked_count=len(result['passages']), relevance_weight=relevance_weight,
                reranker='lexical-v1')
