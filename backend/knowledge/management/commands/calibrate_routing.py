"""Operator command: refit the evidence route on opened question sets and show what the route saves. Never reads a sealed set."""
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
from django.core.management.base import BaseCommand, CommandError

from ... import evidence_reader, evidence_routing, evidence_time, ml_search, reliability
from ...reliability_cases import ABSTAIN
from ...reliability_sets import load
from .calibrate_judge import OPEN_SETS
from .compare_judges import judge
from .measure_reliability import Command as Measure


def examples(questions):
    """Every asked chain, as it looks after one, two and all replies."""
    x, y = [], []
    for q in questions:
        line = evidence_routing.order(q["options"])
        for asked in {min(1, len(line)), min(2, len(line)), len(line)}:
            said = {n: q["strict"][n] for n in line[:asked]}
            for n in said:
                x.append(evidence_routing.features(q["options"], said, n)); y.append(float(q["right"][n]))
    return np.array(x), np.array(y)


def fit(questions, strength=.3):
    """Logistic regression with a small penalty, by Newton steps."""
    x, y = examples(questions)
    w = np.zeros(x.shape[1])
    for _ in range(60):
        p = 1 / (1 + np.exp(-x @ w))
        w -= np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + strength * np.eye(len(w)), x.T @ (p - y) + strength * w)
    return [round(float(v), 3) for v in w]


def play(questions, limits):
    """Counts for one policy. ``limits`` as in routing_calibration.json."""
    counts = dict(right=0, answerable=0, wrong=0, false_answers=0, unanswerable=0, calls=0, second_looks=0, second_embeddings=0)
    outcomes = {}
    original = evidence_routing.policy
    evidence_routing.policy = lambda: limits
    try:
        for q in questions:
            looked, compared = [], []
            best, _, calls = evidence_routing.choose(q["options"], lambda n: q["strict"][n], lambda n: looked.append(n) or q["loose"][n], lambda options: compared.append(1))
            counts["calls"] += calls
            counts["second_looks"] += len(looked)
            counts["second_embeddings"] += len(compared)
            counts["answerable"] += q["answerable"]; counts["unanswerable"] += not q["answerable"]
            right = best is not None and q["right"][best]
            counts["right"] += right
            counts["wrong"] += best is not None and not right and q["answerable"]
            counts["false_answers"] += best is not None and not q["answerable"]
            outcomes[q["id"]] = right if q["answerable"] else best is None
    finally:
        evidence_routing.policy = original
    return counts, outcomes


class Command(BaseCommand):
    help = "Refit the evidence route on opened sets (about 15 minutes). Needs both models of the route; downloads nothing."

    def add_arguments(self, parser):
        parser.add_argument("--sets", nargs="+", choices=OPEN_SETS, default=list(OPEN_SETS))
        parser.add_argument("--save", type=Path, help="Write the weights here. Review them before replacing knowledge/routing_calibration.json")

    def handle(self, sets, save, **options):
        if not evidence_routing.enabled():
            raise CommandError("Set RAG_RESEARCH_ROUTING=1 for this command.")
        collected, limits = {name: self.collect(name) for name in sets}, evidence_routing.policy()
        fixed = dict(limits, asked=evidence_reader.CONSIDERED, clear=2, hopeless=0, certain=0, direct=dict(limits["direct"], said=2))   # Everybody is asked, nothing is asked twice.
        single = dict(limits, certain=0)                                                         # The route without its second look.
        total, before, after, flips = {}, {}, {}, dict(to_correct=0, to_incorrect=0)
        for held in sets:
            rest = [q for n in sets if n != held or len(sets) == 1 for q in collected[n]]
            weights = fit(rest)
            for name, policy in (("fixed", fixed), ("route_without_second_look", single), ("route", limits)):
                counts, outcome = play(collected[held], dict(policy, weights=weights))
                total[name] = {k: total.get(name, {}).get(k, 0) + v for k, v in counts.items()}
                before, after = (outcome, after) if name == "route_without_second_look" else (before, outcome) if name == "route" else (before, after)
            flips["to_correct"] += sum(after[i] and not before[i] for i in after)
            flips["to_incorrect"] += sum(before[i] and not after[i] for i in after)
        curve = {}
        for least in (.2, .35, .5, .65, .8):
            rows = [play(collected[h], dict(limits, least=least, weights=fit([q for n in sets if n != h or len(sets) == 1 for q in collected[n]])))[0] for h in sets]
            curve[str(least)] = {k: sum(r[k] for r in rows) for k in ("right", "wrong", "false_answers")}
        weights = fit([q for n in sets for q in collected[n]])
        self.stdout.write(json.dumps(dict(sets=sets, note="Each set was scored with weights from the other sets.", policies=total, second_look=flips, answers_by_least_score=curve, weights=weights), indent=1))
        if save:
            save.write_text(json.dumps(dict(limits, weights=weights, measured=", ".join(sets)), indent=1) + "\n", "utf-8")

    def collect(self, name):
        questions, owner, measure = load(name), f"reliability:{uuid4()}", Measure()
        measure.questions = questions
        ask = judge(evidence_routing.policy()["judge_model"], owner)
        try:
            documents = {n: measure.add(owner, n, text) for n, text in questions.mine.items()}
            ids, names, found = list(documents.values()), {v: k for k, v in documents.items()}, []
            for case in questions.cases:
                if case.category in ("temporal", "conflict", "two_documents"):
                    continue  # Code settles versions and disagreements.
                reader = evidence_reader.Reader(owner, ids)
                reader.add(ml_search.search(case.question, owner, document_ids=ids)["evidence"])
                need, options = reader.candidates(case.question)
                options = options[:evidence_reader.CONSIDERED]
                shown = evidence_reader.described(need, case.question, options)
                for one, close in zip(shown, reader.closest(evidence_time.timeless(case.question), [" ".join(o["facts"]) for o in shown]) if shown else ()):
                    one["close"] = close
                prompts = [[evidence_reader.prompt(case.question, chain, strict=strict) for _, chain in options] for strict in (True, False)]
                texts = [reliability._plain(" ".join(o["facts"])) for o in shown]
                found.append(dict(id=case.id, options=shown, strict=[ask(p) for p in prompts[0]], loose=[ask(p) for p in prompts[1]], answerable=case.category not in ABSTAIN,
                                  right=[bool(case.must) and all(m.casefold() in t for m in case.must) and {names[s.row["document_id"]] for s in chain} <= set(case.gold)
                                         for t, (_, chain) in zip(texts, options)]))
                self.stderr.write(f"{name} {len(found)}")
            return found
        finally:
            measure.clean([owner])
