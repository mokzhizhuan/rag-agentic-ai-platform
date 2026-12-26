import csv
import io
import json
import unittest

from . import reliability, reliability_review as review

DETAILS = [dict(profile=p, id=i, answer=f"{p} says =1", sources=["[1] a.txt: text"], correct=c, correct_abstention=None)
           for p, answers in (("standard", (True, False, False)), ("research", (True, True, False))) for i, c in zip(("en-01", "en-02", "zh-01"), answers)]


def fill(sheet, reviewer, verdicts, role="review", **more):
    """verdicts: {case_id: (verdict a, verdict b)}"""
    out = io.StringIO()
    writer = csv.DictWriter(out, review.SHOWN + review.FILLED); writer.writeheader()
    for row in csv.DictReader(io.StringIO(sheet)):
        if row["case_id"] in verdicts:
            a, b = verdicts[row["case_id"]]
            row.update(dict(reviewer=reviewer, role=role, reviewed_at="2026-01-31", verdict_a=a, verdict_b=b, support_a="yes", support_b="none", refusal_a="none",
                            refusal_b="none", conflict_a="none", conflict_b="none", preferred="same"), **more)
        writer.writerow(row)
    return out.getvalue()


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.sheet, self.key = review.template(DETAILS, seed=3)

    def test_the_file_does_not_say_which_system_answered(self):
        details = [dict(r, answer="same words") for r in DETAILS]
        sheet, key = review.template(details)
        self.assertNotIn("standard", sheet); self.assertNotIn("research", sheet)
        orders = {json.dumps(review.template(details)[1]) for _ in range(40)}
        self.assertGreater(len(orders), 1)
        with self.assertRaises(ValueError):
            review.template(details[:3])
        with self.assertRaises(ValueError):
            review.template(details[:-1])

    def test_one_reviewer_gives_results_but_no_agreement(self):
        rows, waiting = review.read([fill(self.sheet, "R1", {"en-01": ("correct", "wrong")})], self.key)
        result = review.report(rows, waiting, self.key)
        self.assertEqual((result["agreement"], waiting, result["settings"]["reviewers"]), (None, 2, 1))
        winner = self.key["en-01"]["a"]
        self.assertEqual((result["systems"][winner]["correct"]["value"], result["systems"][winner]["correct"]["n"]), (1.0, 1))

    def test_disagreement_waits_for_a_final_verdict(self):
        same, other = {"en-01": ("correct", "wrong"), "en-02": ("correct", "correct")}, {"en-01": ("correct", "correct"), "en-02": ("correct", "correct")}
        files = [fill(self.sheet, "R1", same), fill(self.sheet, "R2", other)]
        result = review.report(*review.read(files, self.key), self.key)
        self.assertEqual((result["agreement"]["value"], result["excluded"]["open_disagreements"]), (.75, ["en-01"]))
        self.assertEqual(sum(s["correct"]["n"] for s in result["systems"].values()), 2)
        files.append(fill(self.sheet, "R3", {"en-01": ("correct", "partly")}, role="adjudication"))
        result = review.report(*review.read(files, self.key), self.key)
        self.assertEqual((result["excluded"]["open_disagreements"], sum(s["correct"]["n"] for s in result["systems"].values())), ([], 4))

    def test_incomplete_or_repeated_rows_are_refused(self):
        good = {"en-01": ("correct", "wrong")}
        for files in ([fill(self.sheet, "", good)], [fill(self.sheet, "R1", good, reviewed_at="soon")], [fill(self.sheet, "R1", {"en-01": ("fine", "wrong")})],
                      [fill(self.sheet, "R1", good), fill(self.sheet, "r1", good)], [self.sheet], ["a,b\n1,2"]):
            with self.assertRaises(ValueError):
                review.read(files, self.key)

    def test_agreement_beyond_chance(self):
        self.assertEqual(review.kappa([("a", "a"), ("b", "b")]), 1.0)
        self.assertEqual(review.kappa([("a", "a"), ("a", "b"), ("b", "a"), ("b", "b")]), 0.0)
        self.assertIsNone(review.kappa([("a", "a")]))

    def test_paired_comparison(self):
        row = reliability.paired(DETAILS)[0]
        self.assertEqual((row["a"], row["both"], row["only_a"], row["only_b"], row["neither"], row["p"]), ("research", 1, 1, 0, 1, 1.0))
