"""Retrieval-only comparison: identical request scope, bounded sequential profiles."""
import math
from time import perf_counter

from .metadata_filters import normalize_filters

PROFILES = ('standard', 'advanced', 'deep')
FIELDS = {'question', 'profiles', 'document_ids', 'metadata_filters', 'top_k',
          'adaptive', 'score_gap', 'max_chars', 'answer'}
MIN_SIMILARITY = 0.15


class LocalProviderRequired(ValueError):
    pass


def normalize_request(data):
    if type(data) is not dict or set(data) - FIELDS:
        raise ValueError('Unsupported comparison request fields.')
    question = data.get('question')
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000:
        raise ValueError('Question must contain 2-1000 characters.')
    profiles = data.get('profiles', list(PROFILES))
    if (type(profiles) is not list or not 1 <= len(profiles) <= 3
            or any(type(p) is not str or p not in PROFILES for p in profiles)
            or len(set(profiles)) != len(profiles)):
        raise ValueError('Select one to three distinct retrieval profiles.')
    ids = data.get('document_ids')
    if ids is not None and (type(ids) is not list or not 1 <= len(ids) <= 100
            or any(type(i) is not int or not 1 <= i <= 9223372036854775807 for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError('Invalid document scope.')
    k, budget = data.get('top_k', 8), data.get('max_chars', 12000)
    adaptive, gap = data.get('adaptive', True), data.get('score_gap', .15)
    if type(k) is not int or not 2 <= k <= 8:
        raise ValueError('Top-K must be between 2 and 8.')
    if type(budget) is not int or not 1 <= budget <= 12000:
        raise ValueError('Compression budget must be between 1 and 12000.')
    if type(adaptive) is not bool or type(gap) not in (int, float) or not .01 <= gap <= 1:
        raise ValueError('Invalid adaptive configuration.')
    answer = data.get('answer', '')
    if not isinstance(answer, str) or len(answer) > 16000:
        raise ValueError('Invalid optional answer.')
    return {'question': question.strip(), 'profiles': list(profiles),
            'document_ids': list(ids) if ids is not None else None,
            'metadata_filters': normalize_filters(data.get('metadata_filters')),
            'top_k': k, 'adaptive': adaptive, 'score_gap': gap,
            'max_chars': budget, 'answer': answer.strip()}


def _location(row):
    # Do not return parent_text, arbitrary metadata, owner IDs or stored file paths.
    meta = row.get('chunk_metadata')
    source = meta.get('source') if isinstance(meta, dict) else None
    source = source if isinstance(source, dict) else {}
    return {k: source[k] for k in ('format', 'kind', 'block', 'worksheet', 'row', 'section', 'table', 'paragraph', 'page')
            if k in source and type(source[k]) in (str, int)}


def _evidence(row, text, score, citation_id=None):
    return {'chunk_id': row['chunk_id'], 'document_id': row['document_id'],
            'filename': row['filename'], 'page': row['page'], 'chunk_index': row['chunk_index'],
            'text': text, 'score': score, 'citation_id': citation_id, 'source': _location(row),
            'source_spans': row.get('source_spans', []) if citation_id is not None else []}


def semantic_baseline(question, owner_sub, *, document_ids, metadata_filters, top_k, provider, model):
    """Semantic-only lab baseline, with the same scope/threshold as advanced retrieval.

    Do not modify the existing Standard chat or Langflow retrieval contract.
    """
    from django.db.models import Case, F, FloatField, Func, IntegerField, Value, When
    from pgvector.django import CosineDistance
    from .document_scope import apply_document_scope
    from .embeddings import embed
    from .metadata_filters import apply_metadata_filters
    from .models import KnowledgeChunk
    from .retrieval import RetrievalError

    base = apply_document_scope(KnowledgeChunk.objects.all(), owner_sub, document_ids, provider, model)
    base = apply_metadata_filters(base, metadata_filters)
    if not base.exists():
        return []
    try:
        vector = embed([question])[0]
        if not len(vector) or not all(math.isfinite(x) for x in vector) or not any(vector):
            raise ValueError('Invalid embedding.')
        rows = list(base.select_related('document').annotate(
            dims=Func(F('embedding'), function='vector_dims', output_field=IntegerField())).annotate(
            distance=Case(When(dims=len(vector), then=CosineDistance('embedding', vector)),
                          default=Value(None), output_field=FloatField()))
            .filter(distance__lte=1-MIN_SIMILARITY).order_by('distance', 'pk')[:top_k])
        return [{'chunk_id': row.pk, 'document_id': row.document_id, 'filename': row.document.filename,
                 'page': row.page, 'chunk_index': row.index, 'text': row.text,
                 'chunk_metadata': row.chunk_metadata, 'similarity': 1-float(row.distance)}
                for row in rows if row.distance is not None and math.isfinite(float(row.distance))]
    except Exception as exc:
        raise RetrievalError('Semantic baseline failed.') from exc


def compare_retrieval(data, owner_sub):
    from .document_scope import validate_document_scope
    from .embeddings import config
    from .grounding import prepare_grounded_retrieval, validate_grounded_answer
    from .chat_grounding import evidence_sufficient
    from .retrieval import RetrievalError

    options = normalize_request(data)
    if not isinstance(owner_sub, str) or not owner_sub.strip() or len(owner_sub) > 120:
        raise ValueError('Invalid authenticated identity.')
    provider, model = config()
    # No accidental paid embedding calls from the comparison lab.
    if provider != 'ollama':
        raise LocalProviderRequired('Retrieval Lab currently requires local Ollama embeddings.')
    ids = validate_document_scope(owner_sub, options['document_ids'], provider, model)
    question = options['question']
    scope = {'document_ids': ids, 'metadata_filters': options['metadata_filters'], 'top_k': options['top_k']}
    results = []
    for profile in options['profiles']:
        start = perf_counter()
        if profile == 'standard':
            rows = semantic_baseline(question, owner_sub, provider=provider, model=model, **scope)
            if any(len(r['text']) > 100000 for r in rows):
                raise RetrievalError('Oversized baseline evidence.')
            evidence = [_evidence(r, r['text'], r['similarity']) for r in rows]
            size = len('\n\n'.join(r['text'] for r in rows))
            result = {'planned_queries': [question], 'candidate_count': None, 'raw_candidate_count': None,
                      'selected_count': len(rows), 'retained_count': len(rows), 'original_chars': size,
                      'context_chars': size, 'omitted_count': 0, 'score_kind': 'cosine_similarity',
                      'adaptive_selection': None, 'query_diagnostics': [], 'evidence': evidence,
                      'generation_required': None, 'abstention': None, 'grounding': None, 'lexical_sufficient': None}
        else:
            deep = profile == 'deep'
            retrieval = prepare_grounded_retrieval(question, owner_sub, **scope,
                max_queries=3 if deep else 1, rewrite=deep, decompose=deep,
                candidate_limit=20, min_similarity=MIN_SIMILARITY,
                adaptive=options['adaptive'], min_k=2, score_gap=options['score_gap'],
                max_chars=options['max_chars'])
            compression = retrieval['compression']
            scores = {r['chunk_id']: r['rerank_score'] for r in retrieval['passages']}
            evidence = [_evidence(r, '\n'.join(r['excerpts']), scores[r['chunk_id']], r['citation_id'])
                        for r in retrieval['citation_registry']]
            result = {'planned_queries': retrieval['query_plan']['queries'],
                      'candidate_count': retrieval['candidate_count'], 'raw_candidate_count': retrieval['raw_candidate_count'],
                      'selected_count': retrieval['selected_count'], 'retained_count': len(evidence),
                      'original_chars': len('\n\n'.join(r['text'] for r in retrieval['passages'])),
                      'context_chars': compression['context_chars'], 'omitted_count': compression['omitted_count'],
                      'score_kind': 'relative_rerank', 'adaptive_selection': retrieval.get('adaptive_selection'),
                      'query_diagnostics': retrieval['query_diagnostics'], 'evidence': evidence,
                      'generation_required': retrieval['generation_required'], 'abstention': retrieval['abstention'],
                      'grounding': None, 'lexical_sufficient': evidence_sufficient(question, retrieval['citation_registry'])}
        elapsed = round((perf_counter()-start)*1000, 2)
        if profile != 'standard' and options['answer']:
            result['grounding'] = validate_grounded_answer(options['answer'], retrieval['citation_registry'])
        results.append(dict(result, profile=profile, retrieval_ms=elapsed))
    return {'version': 'retrieval-comparison-v1', 'question': question, 'provider': provider,
            'embedding_model': model, 'framework': 'custom', 'execution': 'sequential',
            'generation_performed': False, 'settings': {k: v for k, v in options.items() if k not in ('question', 'answer')},
            'results': results}
