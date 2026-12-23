"""Train and evaluate the neural reranker with whole topics held out.

Offline mode replaces embeddings with character-bigram cosine similarity. It
checks ranking logic without a model server and says nothing about real
embedding quality; use ``manage.py train_reranker --live`` for that.
"""
import argparse
import json
from collections import Counter
from functools import lru_cache
from math import sqrt
from pathlib import Path
from statistics import mean

import numpy as np

from . import bm25, neural_rerank
from .advanced_search import features as token_set, rank_pool
from .multilingual_cases import CASES, LANGUAGES, PASSAGES, TOPICS, corpus
from .rank_fusion import fuse_candidates

METHODS = ("semantic", "advanced", "bm25", "fused", "neural")
FOLDS = 5
THRESHOLD = 0.15


@lru_cache(maxsize=4096)
def _grams(text):
    text = text.casefold()
    return Counter(zip(text, text[1:]))


def offline_similarity(question, texts):
    q = _grams(question)
    def cosine(d):
        return sum(q[g]*d[g] for g in q) / (sqrt(sum(v*v for v in q.values()) * sum(v*v for v in d.values())) or 1)
    return [cosine(_grams(t)) for t in texts]


def live_similarity(embed, batch=12):
    """Embed every question and passage once with the configured provider."""
    texts = list(dict.fromkeys([t for _, _, t in PASSAGES.values()] + [c.question for c in CASES]))
    vectors = {}
    for i in range(0, len(texts), batch):
        for text, vector in zip(texts[i:i+batch], embed(texts[i:i+batch]), strict=True):
            vector = np.asarray(vector, float)
            vectors[text] = vector / (np.linalg.norm(vector) or 1)
    return lambda question, passages: [float(vectors[question] @ vectors[t]) for t in passages]


@lru_cache(maxsize=len(LANGUAGES))
def _corpus(language):
    rows = corpus(language)
    return rows, bm25.Index([(i, text) for i, (_, text) in enumerate(rows)])


def candidates(case, similarity):
    """Build the same two ranked lists that retrieve_candidates returns."""
    rows, index = _corpus(case.corpus)
    scores = dict(enumerate(similarity(case.question, [text for _, text in rows])))
    semantic = sorted((i for i in scores if scores[i] >= THRESHOLD), key=lambda i: (-scores[i], i))[:20]
    lexical = dict(index.search(case.question, 20))
    ids = list(dict.fromkeys([*semantic, *lexical]))
    return dict(semantic=semantic, keyword=list(lexical), candidates=[
        dict(chunk_id=i, key=rows[i][0], text=rows[i][1], similarity=scores[i] if i in semantic else None,
             keyword_score=lexical.get(i)) for i in ids])


def folds():
    topics = list(TOPICS)
    unknown = [c for c in CASES if c.topic is None]
    for n in range(FOLDS):
        held = set(topics[n::FOLDS])
        test = [c for c in CASES if c.topic in held] + unknown[n::FOLDS]
        yield [c for c in CASES if c not in test], test


def fit(cases, similarity, source):
    """Train with modality dropout so neither signal is trusted blindly.

    Each case appears as retrieved, with uninformative similarity, and with no
    lexical overlap (what a cross-language question looks like).
    """
    rng = np.random.default_rng(0)
    x, y = [], []

    def add(case, scorer, keep=len(neural_rerank.FEATURES)):
        rows = fuse_candidates(candidates(case, scorer), top_k=40)
        if rows:  # Everything retrieved but wrong is a mined hard negative.
            values = neural_rerank.features(case.question, rows)
            values[:, keep:] = 0
            x.append(values)
            y.extend(row["key"] == case.gold for row in rows)

    for case in cases:
        add(case, similarity)
        add(case, lambda _, texts: rng.random(len(texts)).tolist())
        add(case, similarity, keep=2)
    return neural_rerank.train(np.vstack(x), np.array(y, float), source=source)


def _existing(case, pool):
    """Batch 1 ranking, with its token-overlap stand-in for PostgreSQL search."""
    terms = token_set(case.question)
    matches = {r["chunk_id"]: len(terms & token_set(r["text"])) for r in pool["candidates"]}
    keyword = sorted((i for i in matches if matches[i]), key=lambda i: (-matches[i], i))
    kept = set(keyword) | set(pool["semantic"])
    return rank_pool(case.question, dict(pool, keyword=keyword, candidates=[
        r for r in pool["candidates"] if r["chunk_id"] in kept]), top_k=5)["advanced"]


def evaluate(similarity, source="offline-proxy"):
    details = []
    for training, testing in folds():
        model = fit(training, similarity, source)
        for case in testing:
            pool = candidates(case, similarity)
            names = {r["chunk_id"]: r["key"] for r in pool["candidates"]}
            fused = fuse_candidates(pool, top_k=40)
            neural = neural_rerank.rerank(case.question, fused, model)
            details.append(dict(
                language=case.language, corpus=case.corpus, topic=case.topic, question=case.question,
                gold=case.gold, confidence=neural[0]["relevance"] if neural else 0.0,
                ranked=dict(semantic=[names[i] for i in pool["semantic"][:5]],
                            advanced=[r["key"] for r in _existing(case, pool)],
                            bm25=[names[i] for i in pool["keyword"][:5]],
                            fused=[r["key"] for r in fused[:5]],
                            neural=[r["key"] for r in neural[:5]])))
    return dict(source=source, details=details)


def summary(details):
    answerable = [r for r in details if r["gold"]]
    result = {}
    for method in METHODS:
        ranks = [r["ranked"][method].index(r["gold"]) + 1 if r["gold"] in r["ranked"][method] else None
                 for r in answerable]
        result[method] = dict(n=len(ranks), recall_at_1=mean(r == 1 for r in ranks),
                              recall_at_3=mean(r is not None and r <= 3 for r in ranks),
                              mrr=mean(1/r if r else 0 for r in ranks)) if ranks else None
    return result


def report(data):
    details = data["details"]
    groups = {"same-language": [r for r in details if r["language"] == r["corpus"]],
              "cross-language": [r for r in details if r["language"] != r["corpus"]]}
    groups.update({lang: [r for r in groups["same-language"] if r["language"] == lang] for lang in LANGUAGES})
    return dict(source=data["source"], cases=len(details), held_out="topic",
                groups={name: summary(rows) for name, rows in groups.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save-weights", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(evaluate(offline_similarity)), indent=2))
    if args.save_weights:
        model = fit(CASES, offline_similarity, "offline-proxy")
        args.save_weights.write_text(json.dumps(model.to_dict()), encoding="utf8")
