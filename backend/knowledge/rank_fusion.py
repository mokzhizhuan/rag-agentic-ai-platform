"""Deterministic reciprocal rank fusion for Phase 12 hybrid candidates."""
from fractions import Fraction


def fuse_candidates(result, *, rank_constant=60, top_k=20):
    """Fuse the two ranked ID lists without changing original evidence.

    Duplicate IDs in a ranking contribute only at their first position.
    Exact rational arithmetic ensures deterministic ties before float export.
    """
    if type(rank_constant) is not int or not 1 <= rank_constant <= 1000:
        raise ValueError('rank_constant must be an integer between 1 and 1000.')
    if type(top_k) is not int or not 1 <= top_k <= 120:
        raise ValueError('top_k must be an integer between 1 and 120.')
    candidates = {}
    for row in result['candidates']:
        pk = row['chunk_id']
        if pk in candidates:
            raise ValueError('Duplicate candidate identity.')
        candidates[pk] = row
    ranks = {}
    for source in ('semantic', 'keyword'):
        for position, pk in enumerate(result[source], 1):
            if pk not in candidates:
                raise ValueError('Ranked candidate is missing evidence.')
            ranks.setdefault(pk, {}).setdefault(source, position)
    if candidates.keys() != ranks.keys():
        raise ValueError('Candidate is missing ranking evidence.')
    scores = {pk: sum((Fraction(1, rank_constant + rank)
                       for rank in source_ranks.values()), Fraction(0))
              for pk, source_ranks in ranks.items()}
    ordered = sorted(scores, key=lambda pk: (-scores[pk], pk))[:top_k]
    return [dict(candidates[pk], rrf_score=float(scores[pk]),
                 semantic_rank=ranks[pk].get('semantic'),
                 keyword_rank=ranks[pk].get('keyword'), fused_rank=i)
            for i, pk in enumerate(ordered, 1)]
