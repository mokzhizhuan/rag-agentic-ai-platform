"""How much checking a question gets before an answer, inside the opt-in Research mode. Off unless RAG_RESEARCH_ROUTING=1.

1. Rules that account for every word answer alone and cost nothing.
2. Otherwise a second embedding model puts the possible chains in order, all in one call.
3. A small local model judges them one at a time, three at most, and stops at the first clear one.
4. A chain that is likely but not certain gets one more look, in another wording.
5. Anything else is a refusal. When a model does not answer, that is said; it never counts as "not in your documents".

Text is never written here, and a model that is missing never lowers what an answer needs.
"""
import json
import math
import os
from functools import lru_cache
from pathlib import Path

ROUTES = ("rules", "clear", "compared", "second_look", "none_close", "refused", "unchecked")


def enabled():
    return os.getenv("RAG_RESEARCH_ROUTING", "0") == "1"


@lru_cache
def policy():
    return json.loads(Path(__file__).with_name("routing_calibration.json").read_text("utf-8"))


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


def choose(options, judge, look_again):
    """(option or None, route, questions put to the model). ``judge`` and ``look_again`` return None when the model did not answer."""
    limits, said, asked = policy(), {}, 0
    best, value = None, 0.0
    for n in order(options)[:limits["asked"]]:
        reply, asked = judge(n), asked + 1
        if reply is None:
            return None, "unchecked", asked
        said[n] = reply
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
