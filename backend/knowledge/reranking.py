"""Bounded local reranking of already-authorized RRF evidence."""
import math
import re


def _tokens(text):
    return re.findall(r'[^\W_]+', text.casefold())


def validate_options(top_k, relevance_weight):
    if type(top_k) is not int or not 1 <= top_k <= 120:
        raise ValueError('top_k must be an integer between 1 and 120.')
    if (type(relevance_weight) not in (int, float)
            or not math.isfinite(relevance_weight) or not 0 <= relevance_weight <= 1):
        raise ValueError('relevance_weight must be between 0 and 1.')


def rerank_passages(question, passages, *, top_k=8, relevance_weight=0.5):
    """Blend normalized RRF with lexical coverage and contiguous phrase match.

    Scores are ranking signals, not calibrated probabilities. Evidence is copied
    unchanged; no new documents are retrieved. Weight zero preserves RRF order.
    """
    validate_options(top_k, relevance_weight)
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000:
        raise ValueError('Question must contain 2-1000 characters.')
    if len(passages) > 120:
        raise ValueError('Too many reranking candidates.')
    query = _tokens(question)
    terms = set(query)
    phrase = ' '.join(query)
    seen = set()
    for row in passages:
        score = row['rrf_score']
        if (row['chunk_id'] in seen or type(score) not in (int, float)
                or not math.isfinite(score) or score <= 0
                or type(row['fused_rank']) is not int or row['fused_rank'] < 1
                or not isinstance(row['text'], str)):
            raise ValueError('Invalid fused evidence.')
        seen.add(row['chunk_id'])
    maximum = max((row['rrf_score'] for row in passages), default=1)
    ranked = []
    for row in passages:
        # Bound lexical processing; retain the entire original evidence.
        tokens = _tokens(row['text'][:20000])
        coverage = len(terms.intersection(tokens)) / len(terms) if terms else 0.0
        exact = bool(phrase and (' ' + phrase + ' ') in (' ' + ' '.join(tokens) + ' '))
        lexical = 0.8 * coverage + 0.2 * exact
        normalized = row['rrf_score'] / maximum
        score = (1 - relevance_weight) * normalized + relevance_weight * lexical
        ranked.append(dict(row, term_coverage=coverage, exact_phrase=exact,
                           normalized_rrf=normalized, rerank_score=score))
    ranked.sort(key=lambda row: (-row['rerank_score'], row['fused_rank'], row['chunk_id']))
    return [dict(row, rerank_rank=i) for i, row in enumerate(ranked[:top_k], 1)]
