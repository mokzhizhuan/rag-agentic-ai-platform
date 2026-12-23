"""In-memory BM25 over an already-authorized corpus.

PostgreSQL's ``simple`` configuration does not segment Chinese, Japanese or
unspaced Korean, so character bigrams are indexed for those scripts.
"""
import re
import unicodedata
from collections import Counter

import numpy as np

from .keyword_query import _STOP

_TOKEN = re.compile(r"[一-鿿ぁ-ヿ가-힣]+|[a-z0-9]+")


def tokenize(text):
    result = []
    for token in _TOKEN.findall(unicodedata.normalize("NFKC", text[:20000]).casefold()):
        if token in _STOP:
            continue
        if token.isascii() or len(token) == 1:
            result.append(token)
        else:
            result.extend(token[i:i+2] for i in range(len(token)-1))
    return result


class Index:
    """Immutable after construction, so instances can be shared between threads."""
    def __init__(self, rows, k1=1.2, b=0.75):
        self.ids, lengths, postings = [], [], {}
        for position, (pk, text) in enumerate(rows):
            counts = Counter(tokenize(text))
            self.ids.append(pk)
            lengths.append(sum(counts.values()))
            for term, count in counts.items():
                postings.setdefault(term, []).append((position, count))
        lengths = np.array(lengths, dtype=np.float32)
        average = max(1.0, float(lengths.mean())) if len(lengths) else 1.0
        self.weights = {}
        for term, entries in postings.items():
            where = np.array([p for p, _ in entries], dtype=np.int32)
            count = np.array([c for _, c in entries], dtype=np.float32)
            idf = np.log1p((len(self.ids) - len(where) + .5) / (len(where) + .5))
            weight = idf * count * (k1 + 1) / (count + k1 * (1 - b + b * lengths[where] / average))
            self.weights[term] = where, weight.astype(np.float32)

    def search(self, query, limit):
        """Return [(identity, score)] for passages sharing at least one term."""
        scores = np.zeros(len(self.ids), dtype=np.float32)
        for term in dict.fromkeys(tokenize(query)):
            if term in self.weights:
                where, weight = self.weights[term]
                scores[where] += weight
        hits = [(self.ids[i], float(scores[i])) for i in np.flatnonzero(scores)]
        return sorted(hits, key=lambda hit: (-hit[1], hit[0]))[:limit]
