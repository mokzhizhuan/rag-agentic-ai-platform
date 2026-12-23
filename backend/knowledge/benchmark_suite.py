"""Five-way comparison. Offline candidates are lexical proxies only."""
import json
from math import sqrt
from types import SimpleNamespace
from .advanced_search import features, rank_pool
from .benchmark_cases import DOCS, evaluate
from .passage_diversity import diversify


def offline(question, cross):
    grams = lambda s: set(zip(s.casefold(), s.casefold()[1:]))
    query = grams(question)
    terms = features(question)
    docs = [(i, name, text, grams(text)) for i, (name, (text, _)) in
            enumerate(DOCS.items(), 1) if not cross or name.startswith("bench-en-")]
    vocab = sorted(set.union(*(d[3] for d in docs)))
    semantic, keyword, rows = [], [], []
    for pk, name, text, tokens in docs:
        score = len(query & tokens) / sqrt(max(1, len(query)*len(tokens)))
        matches = len(terms & features(text))
        if score >= 0.15:
            semantic.append(SimpleNamespace(pk=pk, name=name, distance=1-score,
                            embedding=[int(g in tokens) for g in vocab]))
        if matches:
            keyword.append((-matches, pk))
        if matches or score >= 0.15:
            rows.append(dict(chunk_id=pk, filename=name, text=text))
    semantic.sort(key=lambda x: x.distance)
    pool = dict(semantic=[x.pk for x in semantic], keyword=[i for _, i in sorted(keyword)],
                candidates=rows)
    groups = rank_pool(question, pool)
    return dict({k: [r["filename"] for r in v] for k, v in groups.items()},
                baseline=[x.name for x in semantic[:2]],
                mmr=[x.name for x in diversify(semantic[:8], 2, 0.15)])


def report(run, source):
    from functools import lru_cache
    cached = lru_cache(maxsize=64)(run)
    data = json.loads(evaluate(lambda q, mode, cross: cached(q, cross)[mode]))
    for key in ("fused", "reranked", "advanced"):
        extra = json.loads(evaluate(lambda q, mode, cross: cached(q, cross)[key]))
        data["summary"][key] = extra["summary"]["baseline"]
        for row, other in zip(data["details"], extra["details"], strict=True):
            row[key] = other["baseline"]
    return json.dumps(dict(source=source, **data), ensure_ascii=False, indent=2)


if __name__ == "__main__":
    print(report(offline, "synthetic character similarity and token overlap"))
