"""Statistics for the multilingual retrieval benchmark.

Reports uncertainty, significance, calibration and abstention quality, so a
small synthetic gain is not mistaken for a proven improvement.
"""
import argparse
import json
import sys
from math import comb
from pathlib import Path
from statistics import mean

import numpy as np

from .multilingual_cases import LANGUAGES

BASELINE, CANDIDATE = "advanced", "neural"


def interval(values, samples=2000, seed=0):
    """95% percentile bootstrap interval of the mean."""
    values = np.asarray(values, float)
    draws = np.random.default_rng(seed).integers(0, len(values), (samples, len(values)))
    low, high = np.percentile(values[draws].mean(axis=1), [2.5, 97.5])
    return [round(float(low), 4), round(float(high), 4)]


def paired(old, new):
    """Exact two-sided sign test over questions answered differently."""
    wins = sum(b > a for a, b in zip(old, new, strict=True))
    losses = sum(b < a for a, b in zip(old, new, strict=True))
    n = wins + losses
    p = min(1.0, 2 * sum(comb(n, k) for k in range(min(wins, losses) + 1)) / 2**n) if n else 1.0
    return dict(difference=mean(new) - mean(old), wins=wins, losses=losses, p_value=p)


def calibration(confidences, correct, bins=10):
    """Expected calibration error: average gap between confidence and accuracy."""
    groups = {}
    for confidence, hit in zip(confidences, correct, strict=True):
        groups.setdefault(min(bins - 1, int(confidence * bins)), []).append((confidence, hit))
    rows = [dict(n=len(g), confidence=mean(c for c, _ in g), accuracy=mean(h for _, h in g))
            for _, g in sorted(groups.items())]
    return dict(error=sum(r["n"] * abs(r["confidence"] - r["accuracy"]) for r in rows) / len(confidences), bins=rows)


def abstention(answerable, unknown):
    """How well confidence separates answerable from unanswerable questions."""
    pairs = [(a > u) + .5 * (a == u) for a in answerable for u in unknown]
    def accuracy(t):
        return mean(a >= t for a in answerable), mean(u < t for u in unknown)
    best = max(sorted(set(answerable)), key=lambda t: sum(accuracy(t)))
    answered, refused = accuracy(best)
    return dict(auroc=mean(pairs), threshold=best, answered=answered, refused=refused)


def _hits(rows, method):
    return [float(r["ranked"][method][:1] == [r["gold"]]) for r in rows if r["gold"]]


def report(data):
    details = data["details"]
    same = [r for r in details if r["language"] == r["corpus"]]
    cross = [r for r in details if r["language"] != r["corpus"]]
    answerable = [r for r in same if r["gold"]]
    unknown = [r["confidence"] for r in details if not r["gold"]]
    languages = {}
    for language in LANGUAGES:
        rows = [r for r in answerable if r["language"] == language]
        languages[language] = {m: dict(n=len(rows), recall_at_1=mean(_hits(rows, m)), interval=interval(_hits(rows, m)))
                               for m in (BASELINE, CANDIDATE)}
    recall = mean(_hits(cross, CANDIDATE))
    return dict(
        source=data["source"], cases=len(details), languages=languages,
        weakest_language=min(LANGUAGES, key=lambda l: languages[l][CANDIDATE]["recall_at_1"]),
        comparison=dict(baseline=BASELINE, candidate=CANDIDATE,
                        **paired(_hits(answerable, BASELINE), _hits(answerable, CANDIDATE))),
        cross_language=dict(n=len(_hits(cross, CANDIDATE)), recall_at_1=recall,
                            note=None if recall else "No signal. The offline proxy cannot match across languages; "
                                                     "run train_reranker --live with an embedding model."),
        calibration=calibration([r["confidence"] for r in answerable], _hits(answerable, CANDIDATE)),
        abstention=abstention([r["confidence"] for r in answerable], unknown))


def gate(current, previous, tolerance=0.05):
    """Return regressions larger than the tolerance. Both runs must be comparable."""
    def identity(data):
        return data["source"], [(r["question"], r["corpus"], r["gold"]) for r in data["details"]]
    if identity(current) != identity(previous):
        raise ValueError("Different benchmark source or cases")
    new, old = report(current), report(previous)
    checks = [(f"{l} recall@1", old["languages"][l][CANDIDATE]["recall_at_1"],
               new["languages"][l][CANDIDATE]["recall_at_1"]) for l in LANGUAGES]
    checks += [("cross-language recall@1", old["cross_language"]["recall_at_1"], new["cross_language"]["recall_at_1"]),
               ("abstention AUROC", old["abstention"]["auroc"], new["abstention"]["auroc"])]
    return [f"{name}: {before:.1%} -> {after:.1%}" for name, before, after in checks
            if before - after > tolerance + 1e-12]


def main():
    from . import rerank_benchmark as benchmark
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Saved results; default runs the offline benchmark")
    parser.add_argument("--previous", type=Path, help="Fail with exit code 2 on regression from this run")
    parser.add_argument("--save", type=Path, help="Save raw results for later comparison")
    args = parser.parse_args()
    data = json.loads(args.input.read_text("utf8")) if args.input else benchmark.evaluate(benchmark.offline_similarity)
    result = report(data)
    if args.previous:
        result["regressions"] = gate(data, json.loads(args.previous.read_text("utf8")))
    if args.save:
        args.save.write_text(json.dumps(data, ensure_ascii=False), "utf8")
    print(json.dumps(result, indent=2))
    return 2 if result.get("regressions") else 0


if __name__ == "__main__":
    sys.exit(main())
