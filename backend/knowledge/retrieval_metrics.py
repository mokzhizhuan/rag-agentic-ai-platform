"""Binary chunk-level metrics. Missing relevance labels are not zero scores."""
import math
from statistics import mean, median


def score_ranking(ranked, relevant, k):
    if type(k) is not int or not 1 <= k <= 8:
        raise ValueError('Invalid evaluation K.')
    if any(type(x) is not int or x <= 0 for x in [*ranked, *relevant]):
        raise ValueError('Invalid chunk identity.')
    if len(set(ranked)) != len(ranked) or len(set(relevant)) != len(relevant):
        raise ValueError('Duplicate chunk identity.')
    ranked, relevant = ranked[:k], set(relevant)
    hits = [i for i, x in enumerate(ranked, 1) if x in relevant]
    if not relevant:
        return dict(precision_at_k=None, recall_at_k=None, mrr=None, ndcg_at_k=None,
                    hit=None, returned_precision=None, empty_correct=not ranked)
    dcg = sum(1/math.log2(i+1) for i in hits)
    ideal = sum(1/math.log2(i+1) for i in range(1,min(k,len(relevant))+1))
    return dict(precision_at_k=len(hits)/k, recall_at_k=len(hits)/len(relevant),
                mrr=1/hits[0] if hits else 0., ndcg_at_k=dcg/ideal,
                hit=float(bool(hits)), returned_precision=len(hits)/len(ranked) if ranked else 0.,
                empty_correct=None)


def summarize(rows):
    if not rows:
        raise ValueError('No observations.')
    values = sorted(r['retrieval_ms'] for r in rows)
    if any(type(v) not in (float,int) or not math.isfinite(v) or v<0 for v in values):
        raise ValueError('Invalid latency.')
    out = dict(observations=len(rows), mean_ms=mean(values), median_ms=median(values),
               p95_ms=values[math.ceil(.95*len(values))-1])
    for key in ('precision_at_k','recall_at_k','mrr','ndcg_at_k','hit','returned_precision','empty_correct',
                'context_reduction','grounding_correct','citation_validity','citation_coverage','keyword_hit_rate','sufficiency_correct'):
        eligible = [r[key] for r in rows if r.get(key) is not None]
        out[key] = mean(eligible) if eligible else None
        out[key+'_n'] = len(eligible)
    return out
