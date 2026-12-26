"""Saved answers are scored together, and refusing everything or being away never passes."""
import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from .management.commands import score_answers
from .reliability_cases import ABSTAIN
from .reliability_sets import load
from .research_chat import UNCHECKED, nothing_found

SET = load("development4")


def arm(folder, name, say, **changes):
    documents = {n: i for i, n in enumerate([*SET.mine, *SET.others], 1)}
    replies = [dict(profile="research", id=c.id, reply=dict(dict(text=say(c), sources=[], first_token_ms=1, total_ms=5, error=None))) for c in SET.cases]
    path = Path(folder) / f"{name}.json"
    path.write_text(json.dumps(dict(dict(set=SET.name, revision=SET.revision, documents=documents, replies=replies, settings={}), **changes)), "utf-8")
    return f"{name}={path}"


class ScoreTests(SimpleTestCase):
    def score(self, *arms):
        out = StringIO()
        call_command("score_answers", *arms, stdout=out)
        return json.loads(out.getvalue())

    def test_versions_side_by_side(self):
        knows = lambda c: ("; ".join(c.must) + ".") if c.must else nothing_found(c.question)
        with tempfile.TemporaryDirectory() as folder:
            report = self.score(arm(folder, "refuses", lambda c: nothing_found(c.question)), arm(folder, "knows", knows), arm(folder, "away", lambda c: UNCHECKED[0]))
        answerable, rest = sum(c.category not in ABSTAIN for c in SET.cases), sum(c.category in ABSTAIN for c in SET.cases)
        refuses, away = report["arms"]["refuses"], report["arms"]["away"]
        self.assertEqual((refuses["correct"]["right"], refuses["refused_correctly"]["right"]), (0, rest))
        self.assertEqual((away["refused_correctly"]["right"], away["errors"]), (0, {"model_unavailable": len(SET.cases)}))     # An outage is no correct refusal.
        self.assertEqual(report["pairs"]["refuses -> knows"]["gained"], report["arms"]["knows"]["correct"]["right"])
        self.assertGreater(report["arms"]["knows"]["correct"]["right"], answerable * .8)
        self.assertEqual(report["human_reviewed"], 0)

    def test_gates_are_fixed_and_refusing_everything_fails(self):
        row = lambda right, of: dict(right=right, of=of)
        make = lambda correct, words, linked, refused, **more: dict(dict(correct=row(correct, 128), refused_correctly=row(refused, 32), by_category=dict(paraphrase=row(words, 48), linked=row(linked, 48)), errors={}, disclosed=0, invented_citations=0), **more)
        limits = dict(answerable=[103, 128], paraphrase=[36, 48], linked=[40, 48], refusals=[31, 32])
        passed = lambda candidate: {k for k, g in score_answers.gates("new", dict(old=make(60, 2, 41, 32), new=candidate), "old", limits).items() if not g["passed"]}
        self.assertEqual(passed(make(0, 0, 0, 32)), {"answerable", "paraphrase", "linked", "linked_no_worse_than_old"})
        self.assertEqual(passed(make(110, 40, 41, 31)), {"refusals_no_worse_than_old"})
        self.assertEqual(passed(make(110, 40, 41, 32, errors={"timeout": 1})), {"no_errors_or_disclosures"})
        self.assertEqual(passed(make(110, 40, 41, 32)), set())

    def test_the_sign_test(self):
        self.assertEqual((score_answers.chance(0, 0), score_answers.chance(5, 5)), (1.0, 1.0))
        self.assertAlmostEqual(score_answers.chance(10, 0), 2 / 1024)

    def test_other_or_missing_questions_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            for changes, reason in ((dict(revision="0"), "other questions"), (dict(replies=[dict(profile="research", id=SET.cases[0].id, reply={})]), "incomplete")):
                with self.assertRaisesRegex(CommandError, reason):
                    self.score(arm(folder, "one", lambda c: "", **changes))
