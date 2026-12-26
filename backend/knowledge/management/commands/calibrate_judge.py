"""Operator command: measure how well the local model judges evidence, and refit the weights. Never reads a sealed set."""
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
from django.core.management.base import BaseCommand, CommandError

from ... import ai_search, evidence_reader, ml_search, reliability
from ...reliability_cases import ABSTAIN
from ...reliability_sets import SEALED, SEALS, load
from .measure_reliability import Command as Measure

OPEN_SETS = ("regression", "development", "development2", "development3", "development4", "development5", "development6", "holdout")
assert SEALED not in OPEN_SETS and "holdout2" not in OPEN_SETS and "holdout" in SEALS


def examples(questions):
    """One example per judged chain, as it looks after two replies and after all of them."""
    x, y = [], []
    for q in questions:
        for asked in {min(2, len(q["said"])), len(q["said"])}:
            for n in range(asked):
                x.append(evidence_reader.features(q["options"], q["said"][:asked], n)); y.append(float(q["right"][n]))
    return np.array(x), np.array(y)


def fit(questions, strength=.1):
    """Logistic regression with a small penalty, by Newton steps."""
    x, y = examples(questions)
    w = np.zeros(x.shape[1])
    for _ in range(60):
        p = 1 / (1 + np.exp(-x @ w))
        w -= np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + strength * np.eye(len(w)), x.T @ (p - y) + strength * w)
    return w


def outcome(questions, w, threshold):
    """(right answers, answerable, wrong answers, right refusals, unanswerable), before the strict second question."""
    right = wrong = refused = 0
    for q in questions:
        value, n = max(((1 / (1 + np.exp(-float(np.array(evidence_reader.features(q["options"], q["said"], n)) @ w))), n) for n in range(len(q["said"]))), default=(0, 0))
        if value >= threshold:
            right, wrong = right + q["right"][n], wrong + (not q["right"][n])
        else:
            refused += not q["answerable"]
    answerable = sum(q["answerable"] for q in questions)
    return right, answerable, wrong, refused, len(questions) - answerable


class Command(BaseCommand):
    help = "Ask the local model about evidence for the opened question sets (about 10 minutes) and fit the weights of the evidence judge."

    def add_arguments(self, parser):
        parser.add_argument("--sets", nargs="+", choices=OPEN_SETS, default=list(OPEN_SETS))
        parser.add_argument("--save", type=Path, help="Write the weights here. Review them before replacing knowledge/judge_calibration.json")

    def handle(self, sets, save, **options):
        if not evidence_reader.reworded():
            raise CommandError("These weights are for questions in other words. Set RAG_RESEARCH_REWORDED=1 for this command.")
        collected = {name: self.collect(name) for name in sets}
        for held in sets if len(sets) > 1 else ():
            w = fit([q for n in sets if n != held for q in collected[n]])
            self.show(f"{held}, weights from the other sets", collected[held], w)
        everything = [q for n in sets for q in collected[n]]
        w = fit(everything)
        self.show("all sets", everything, w)
        if save:
            old = evidence_reader.calibration()
            save.write_text(json.dumps(dict(old, weights=[round(float(v), 3) for v in w], embedding_model=ml_search.config()[1],
                                            chat_model=evidence_reader.chat_model(), measured=", ".join(sets)), indent=1) + "\n", "utf-8")

    def show(self, title, questions, w):
        for threshold in (.25, .35, .5, .6):
            right, answerable, wrong, refused, rest = outcome(questions, w, threshold)
            self.stdout.write(f"{title}: threshold {threshold}: {right}/{answerable} right, {wrong} wrong, {refused}/{rest} refused correctly")

    def collect(self, name):
        questions, owner, measure = load(name), f"reliability:{uuid4()}", Measure()
        measure.questions = questions
        try:
            documents = {n: measure.add(owner, n, text) for n, text in questions.mine.items()}
            ids, names, found = list(documents.values()), {v: k for k, v in documents.items()}, []
            for case in questions.cases:
                if case.category in ("temporal", "conflict", "two_documents"):
                    continue  # Versions and disagreements are settled by code, not by the judge.
                generate, _ = ai_search.generator(case.question, owner, ids)
                reader = evidence_reader.Reader(owner, ids)
                reader.add(ml_search.search(case.question, owner, document_ids=ids)["evidence"])
                need, options = reader.candidates(case.question)
                options, replies, right = options[:evidence_reader.ASKED], [], []
                for _, chain in options:
                    text = reliability._plain(" ".join(evidence_reader.facts(chain)))
                    said = generate(evidence_reader.prompt(case.question, chain), True)
                    if said is None:
                        raise CommandError("This model does not report probabilities. Ollama 0.12.11 or newer is needed.")
                    replies.append(said)
                    right.append(bool(case.must) and all(m.casefold() in text for m in case.must) and {names[s.row["document_id"]] for s in chain} <= set(case.gold))
                found.append(dict(options=evidence_reader.described(need, case.question, options), said=replies, right=right, answerable=case.category not in ABSTAIN))
                self.stderr.write(f"{name} {len(found)}")
            return found
        finally:
            measure.clean([owner])
