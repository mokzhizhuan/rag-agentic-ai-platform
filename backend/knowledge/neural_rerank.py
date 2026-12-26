"""CPU neural reranking.

The default reranker is a small feed-forward network over language-independent
matching features. It outputs a relevance probability, which also serves as the
retrieval confidence. An optional ONNX cross-encoder can replace it.
"""
import json
import os
from collections import Counter
from functools import lru_cache
from math import log1p
from pathlib import Path

import numpy as np

from .bm25 import tokenize
from .evidence_text import codes, sibling

FEATURES = ("semantic_relative", "rank_fusion", "lexical_relative", "coverage",
            "rare_coverage", "longest_match", "passage_focus")
WEIGHTS = Path(__file__).with_name("reranker_weights.json")


def _longest_match(query, passage):
    best, previous = 0, [0] * (len(passage) + 1)
    for q in query[:64]:
        current = [0]
        for j, p in enumerate(passage[:400], 1):
            current.append(previous[j-1] + 1 if q == p else 0)
        best, previous = max(best, *current), current
    return best


def _relative(values):
    top = max(values, default=0)
    return [max(0.0, v / top) if top > 0 else 0.0 for v in values]


def features(question, rows):
    """One row per candidate, every value in [0, 1] and relative to this pool."""
    query = tokenize(question)
    terms = set(query)
    tokens = [tokenize(row["text"]) for row in rows]
    frequency = Counter(t for passage in tokens for t in set(passage) & terms)
    rarity = {t: log1p(len(rows) / (frequency[t] or .5)) for t in terms}
    total = sum(rarity.values()) or 1
    columns = [_relative([row.get("similarity") or 0 for row in rows]),
               _relative([row.get("rrf_score") or 0 for row in rows]),
               _relative([row.get("keyword_score") or 0 for row in rows])]
    lexical = []
    for passage in tokens:
        shared = terms & set(passage)
        lexical.append((len(shared) / max(1, len(terms)), sum(rarity[t] for t in shared) / total,
                        _longest_match(query, passage) / max(1, min(64, len(query))),
                        len(shared) / max(1, len(set(passage)))))
    values = np.column_stack([*columns, np.array(lexical).reshape(len(rows), 4)]) if rows else np.zeros((0, 7))
    return np.clip(values.astype(float), 0, 1)


class Network:
    """One hidden tanh layer and a sigmoid output."""
    def __init__(self, w1, b1, w2, b2, source="unspecified"):
        self.w1, self.b1, self.w2, self.b2 = (np.asarray(v, dtype=float) for v in (w1, b1, w2, b2))
        self.source = source
        hidden = self.b1.shape[0] if self.b1.ndim == 1 else -1
        if (self.w1.shape != (len(FEATURES), hidden) or self.w2.shape != (hidden,) or self.b2.shape != ()
                or not all(np.isfinite(v).all() for v in (self.w1, self.b1, self.w2, self.b2))):
            raise ValueError("Invalid reranker weights")

    def predict(self, x):
        z = np.tanh(x @ self.w1 + self.b1) @ self.w2 + self.b2
        return 1 / (1 + np.exp(-np.clip(z, -40, 40)))

    def to_dict(self):
        return dict(features=list(FEATURES), source=self.source, w1=self.w1.tolist(),
                    b1=self.b1.tolist(), w2=self.w2.tolist(), b2=float(self.b2))

    @classmethod
    def from_dict(cls, data):
        if data.get("features") != list(FEATURES):
            raise ValueError("Reranker weights use different features")
        return cls(data["w1"], data["b1"], data["w2"], data["b2"], data.get("source", "unspecified"))


def train(x, y, *, hidden=8, epochs=600, rate=.02, decay=1e-3, seed=0, source="unspecified"):
    """Full-batch Adam on cross-entropy. Unweighted, so outputs stay calibrated."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    rng = np.random.default_rng(seed)
    params = [rng.normal(0, .5, (x.shape[1], hidden)), np.zeros(hidden),
              rng.normal(0, .5, hidden), np.zeros(())]
    first, second = ([np.zeros_like(p) for p in params] for _ in range(2))
    for step in range(1, epochs + 1):
        w1, b1, w2, b2 = params
        h = np.tanh(x @ w1 + b1)
        error = (1 / (1 + np.exp(-np.clip(h @ w2 + b2, -40, 40))) - y) / len(y)
        back = np.outer(error, w2) * (1 - h * h)
        gradients = [x.T @ back + decay * w1, back.sum(0), h.T @ error + decay * w2, error.sum()]
        for i, g in enumerate(gradients):
            first[i] = .9 * first[i] + .1 * g
            second[i] = .999 * second[i] + .001 * g * g
            params[i] = params[i] - rate * (first[i] / (1 - .9**step)) / (
                np.sqrt(second[i] / (1 - .999**step)) + 1e-8)
    return Network(*params, source=source)


@lru_cache(maxsize=2)
def _load(path):
    return Network.from_dict(json.loads(Path(path).read_text(encoding="utf8")))


def default_model():
    return _load(os.getenv("RAG_RERANKER_WEIGHTS") or str(WEIGHTS))


class CrossEncoder:
    """Joint question/passage scoring with a local ONNX model. No downloads."""
    source = "cross-encoder"

    def __init__(self, session, tokenizer, inputs):
        self.session, self.tokenizer, self.inputs = session, tokenizer, tuple(inputs)

    def score(self, question, texts, batch=8):
        scores = []
        for start in range(0, len(texts), batch):
            encoded = self.tokenizer.encode_batch([(question, t) for t in texts[start:start+batch]])
            width = max(len(e.ids) for e in encoded)
            def pad(name):
                return np.array([list(getattr(e, name)) + [0]*(width-len(e.ids)) for e in encoded], dtype=np.int64)
            feed = {"input_ids": pad("ids"), "attention_mask": pad("attention_mask"),
                    "token_type_ids": pad("type_ids")}
            logits = np.asarray(self.session.run(None, {k: feed[k] for k in self.inputs})[0], dtype=float)
            logits = logits.reshape(len(encoded), -1)
            if logits.shape[1] not in (1, 2) or not np.isfinite(logits).all():
                raise ValueError("Unexpected cross-encoder output")
            z = logits[:, -1] - (logits[:, 0] if logits.shape[1] == 2 else 0)
            scores.extend((1 / (1 + np.exp(-np.clip(z, -40, 40)))).tolist())
        return scores


@lru_cache(maxsize=1)
def _load_cross_encoder(folder):
    try:
        import onnxruntime
        from tokenizers import Tokenizer
    except ImportError:
        raise ValueError("Install requirements-ml.txt to use a cross-encoder") from None
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = int(os.getenv("RAG_CROSS_ENCODER_THREADS", "2"))
    session = onnxruntime.InferenceSession(str(Path(folder) / "model.onnx"), options,
                                           providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(Path(folder) / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=384)
    tokenizer.no_padding()  # Dynamic padding is applied per batch above.
    return CrossEncoder(session, tokenizer, [i.name for i in session.get_inputs()])


def cross_encoder():
    """Return the configured cross-encoder, or None when the feature is off."""
    folder = os.getenv("RAG_CROSS_ENCODER_DIR", "").strip()
    return _load_cross_encoder(folder) if folder else None


SIBLING = .05  # Another item's facts are close to worthless, however similar the sentence.


def rerank(question, rows, model):
    """Order rows by relevance probability. Evidence fields are copied unchanged."""
    if not rows:
        return []
    scores = (model.score(question, [r["text"] for r in rows]) if isinstance(model, CrossEncoder)
              else model.predict(features(question, rows)).tolist())
    if asked := codes(question):
        scores = [score * SIBLING if sibling(asked, r["text"]) else score for score, r in zip(scores, rows, strict=True)]
    ranked = [dict(row, relevance=score) for row, score in zip(rows, scores, strict=True)]
    return sorted(ranked, key=lambda r: (-r["relevance"], -(r.get("rrf_score") or 0), r["chunk_id"]))
