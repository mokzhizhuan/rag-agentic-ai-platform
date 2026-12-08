"""Opt-in bounded selection of already-ranked, authorized evidence."""
import math
import re


def validate_adaptive(adaptive, min_k, top_k, score_gap):
    if type(adaptive) is not bool:
        raise ValueError('Invalid adaptive flag.')
    if type(min_k) is not int or not 1 <= min_k <= 8:
        raise ValueError('Invalid adaptive minimum.')
    if adaptive and (type(top_k) is not int or not min_k <= top_k <= 8):
        raise ValueError('Adaptive top_k must be between min_k and 8.')
    if type(score_gap) not in (float, int) or not math.isfinite(score_gap) or not 0 < score_gap <= 1:
        raise ValueError('Invalid adaptive score gap.')


def select_adaptive(question, passages, *, query_count=1, min_k=2, top_k=8, score_gap=0.15):
    """Choose a ranked prefix; scores are relative signals, not confidence.

    No evidence is fetched here. The upstream retrieval thresholds remain intact.
    The minimum is a soft target, not a requirement to manufacture evidence.
    """
    validate_adaptive(True, min_k, top_k, score_gap)
    if not isinstance(question, str) or not 2 <= len(question.strip()) <= 1000:
        raise ValueError('Invalid question.')
    if type(query_count) is not int or not 1 <= query_count <= 5:
        raise ValueError('Invalid query count.')
    if not isinstance(passages, (list, tuple)) or len(passages) > 120:
        raise ValueError('Invalid ranked passages.')
    previous = 1.0
    seen = set()
    for row in passages:
        if not isinstance(row, dict):
            raise ValueError('Invalid ranked evidence.')
        score = row.get('rerank_score')
        pk = row.get('chunk_id')
        if (type(pk) is not int or pk in seen or type(score) not in (int, float)
                or not math.isfinite(score) or not 0 <= score <= previous):
            raise ValueError('Invalid ranked evidence.')
        previous = score
        seen.add(pk)
    tokens = re.findall(r'[^\W_]+', question.casefold())
    broad = bool(re.search(r'\b(entire|comprehensive|architecture|all|end.to.end)\b', question, re.I))
    moderate = bool(re.search(r'\b(compare|contrast|explain|why|how|difference)\b', question, re.I))
    if broad or query_count >= 3 or len(tokens) >= 24:
        complexity, target = 'complex', 8
    elif moderate or query_count >= 2 or len(tokens) >= 12:
        complexity, target = 'moderate', 5
    else:
        complexity, target = 'simple', 3
    target = min(top_k, max(min_k, target))
    count = min(target, len(passages))
    reason = 'empty' if not count else ('candidate_limit' if len(passages) < target else 'query_target')
    for i in range(1, count):
        # A pronounced gap can stop even before the soft minimum.
        if passages[i-1]['rerank_score'] - passages[i]['rerank_score'] >= score_gap:
            count, reason = i, 'score_gap'
            break
    selected = list(passages[:count])
    return selected, {'policy': 'adaptive-top-k-v1', 'complexity': complexity,
        'target_k': target, 'selected_k': count, 'available_count': len(passages),
        'reason': reason, 'min_k': min_k, 'max_k': top_k, 'score_gap': score_gap}
