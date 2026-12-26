"""How much checking a question gets before an answer, inside the opt-in Research mode.

Off unless RAG_RESEARCH_ROUTING=1 (two embedding models) or RAG_RESEARCH_COMPACT=1 (only the one that already indexes
the documents; it wins when both are set). Each has its own weights.

1. Rules that account for every word answer alone and cost nothing.
2. When one chain is well ahead and fits, a small local model is asked about it alone. If it is sure, that is the answer.
3. Otherwise a second embedding model puts the chains in order, all in one call, and the small model judges
   them one at a time, three at most besides the first, and stops at a clear one.
4. A chain that is likely but not certain gets one more look, in another wording.
5. Anything else is a refusal. When a model does not answer, that is said; it never counts as "not in your documents".

Text is never written here, and a model that is missing never lowers what an answer needs.
"""
import json
import math
import os
from functools import lru_cache
from pathlib import Path

ROUTES = ("direct", "clear", "compared", "second_look", "none_close", "refused", "unchecked")


def compact():
    return os.getenv("RAG_RESEARCH_COMPACT", "0") == "1"


def enabled():
    return compact() or os.getenv("RAG_RESEARCH_ROUTING", "0") == "1"


@lru_cache
def _read(name):
    return json.loads(Path(__file__).with_name(name).read_text("utf-8"))


def policy():
    return _read("compact_calibration.json" if compact() else "routing_calibration.json")


def fitted(embedding_model):
    """The weights only hold for the models they were measured with."""
    return embedding_model.removesuffix(":latest") == policy()["embedding_model"]


def _odds(p):
    p = min(max(p, .001), .999)
    return math.log(p / (1 - p))


def order(options):
    """Closest first. An option: similarity, close, facts, same_language, fits."""
    return sorted(range(len(options)), key=lambda n: -(options[n]["close"] + options[n]["similarity"] / 2 + .03 * options[n]["same_language"] + .03 * options[n]["fits"]))


def features(options, said, n):
    """``said``: {option: how likely the model said it answers}, for the ones asked so far."""
    one, mine = options[n], set(options[n]["facts"])
    others = [i for i, o in enumerate(options) if i != n and not mine & set(o["facts"])]
    lead = lambda name: 10 * (one[name] - max((options[i][name] for i in others), default=one[name] - .15))
    return (_odds(said[n]), _odds(said[n]) - max((_odds(said[i]) for i in others if i in said), default=-2.0),
            10 * (one["similarity"] - .8), lead("similarity"), 10 * (one["close"] - .6), lead("close"),
            float(one["same_language"]), float(one["fits"]), len(one["facts"]) - 1, 1.0)


def likely(options, said, n):
    return 1 / (1 + math.exp(-max(-30, min(30, sum(w * f for w, f in zip(policy()["weights"], features(options, said, n)))))))


def ahead(options):
    """The option that wording and meaning already single out, or None."""
    if not options:
        return None
    n = max(range(len(options)), key=lambda n: options[n]["similarity"] + .06 * options[n]["same_language"] + .03 * options[n]["fits"])
    one, mine, limits = options[n], set(options[n]["facts"]), policy()["direct"]
    rival = max((o["similarity"] for i, o in enumerate(options) if i != n and not mine & set(o["facts"])), default=.5)
    clear = one["similarity"] >= limits["similarity"] and one["similarity"] - rival >= limits["lead"] and one["fits"] and one["same_language"]
    return n if clear else None


def choose(options, judge, look_again, compare):
    """(option or None, route, questions put to the model).

    ``judge`` and ``look_again`` return None when the model did not answer. ``compare`` fills in "close" and is only called when needed.
    """
    limits, said, asked, known = policy(), {}, 0, {}
    first = ahead(options)
    if first is not None:
        known[first], asked = judge(first), 1
        if known[first] is None:
            return None, "unchecked", asked
        if known[first] >= limits["direct"]["said"]:
            return first, "direct", asked
    if options:
        compare(options)
    best, value = None, 0.0
    for n in order(options)[:limits["asked"]]:
        if n not in known:
            known[n], asked = judge(n), asked + 1
        if known[n] is None:
            return None, "unchecked", asked
        said[n] = known[n]
        value, best = max((likely(options, said, i), i) for i in said)
        if value >= limits["clear"] or len(said) >= 2 and max(said.values()) < limits["hopeless"]:
            break
    if best is None or value < limits["least"]:
        return None, "refused" if best is not None else "none_close", asked
    if value >= limits["certain"]:
        return best, "clear" if len(said) == 1 else "compared", asked
    reply = look_again(best)
    if reply is None:
        return None, "unchecked", asked + 1
    return (best, "second_look", asked + 1) if reply >= limits["agree"] else (None, "refused", asked + 1)
