"""Only a person's own signature makes a case human-reviewed."""
import csv
import io
import json
import tempfile
from hashlib import sha256
from io import StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from . import case_review
from .reliability_sets import FOLDER, load

SET = load("development4")
SEAL = sha256((FOLDER / "development4.txt").read_bytes()).hexdigest()


def filled(rows=1, **changes):
    table = list(csv.DictReader(io.StringIO(case_review.sheet(SET, SEAL))))
    for row in table[:rows]:
        row.update(dict(decision="accept", reviewer="Anna K.", reviewed_at="2026-12-27", signature=case_review.SIGNATURE), **changes)
    out = io.StringIO()
    writer = csv.DictWriter(out, table[0]); writer.writeheader(); writer.writerows(table)
    return out.getvalue()


class ReviewTests(SimpleTestCase):
    def test_an_untouched_sheet_proves_nothing(self):
        result = case_review.count(SET, SEAL, [case_review.sheet(SET, SEAL)])
        self.assertEqual((result["human_reviewed"], result["cases"]), (0, len(SET.cases)))

    def test_signed_rows_count_once_per_person(self):
        result = case_review.count(SET, SEAL, [filled(3), filled(2, reviewer="Ben", decision="reject")])
        self.assertEqual((result["human_reviewed"], result["reviewers"], result["reviewed_twice"], result["disagreements"], result["accepted"]), (3, 2, 2, 2, 1))
        with self.assertRaisesRegex(ValueError, "already reviewed"):
            case_review.count(SET, SEAL, [filled(), filled()])

    def test_what_is_not_a_signature(self):
        for changes, reason in ((dict(signature=""), "signature"), (dict(signature="yes"), "signature"), (dict(decision="fine"), "decision"), (dict(reviewer=" "), "name"),
                                (dict(reviewer="Claude"), "person"), (dict(reviewer="review bot"), "person"), (dict(expected_facts="7"), "changed"), (dict(set_sha256="0"), "changed")):
            with self.assertRaisesRegex(ValueError, reason, msg=str(changes)):
                case_review.count(SET, SEAL, [filled(**changes)])

    def test_the_sheet_shows_evidence_and_no_private_text(self):
        text = case_review.sheet(SET, SEAL)
        for private in SET.others.values():
            self.assertNotIn(private, text)
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertTrue(all(r["evidence"] and (r["refusal_rationale"] or r["expected_facts"] != "A refusal") for r in rows))
        self.assertLessEqual({"prose", "table", "revision", "conflict"}, {p["kind"] for name in ("development5", "development4") for p in case_review.provenance(load(name))})
        self.assertEqual(len({p["passage"] for p in case_review.provenance(SET)}), len(case_review.provenance(SET)))

    def test_the_command_never_overwrites_a_package(self):
        with tempfile.TemporaryDirectory() as folder:
            target, out = Path(folder) / "review", StringIO()
            call_command("review_cases", questions="development4", package=target, stdout=out)
            self.assertIn("Human reviews so far: 0", out.getvalue())
            with self.assertRaisesRegex(CommandError, "already exists"):
                call_command("review_cases", questions="development4", package=target)
            call_command("review_cases", questions="development4", count=[target / "sheet.csv"], stdout=out)
            self.assertIn('"human_reviewed": 0', out.getvalue())


class BlindAnswerTests(SimpleTestCase):
    def setUp(self):
        self.questions = load("public1")
        plain = {c.id: ("A refusal.", ()) for c in self.questions.cases}
        case = next(c for c in self.questions.cases if c.gold)
        self.case, answers = case.id, dict(old=plain, new=dict(plain, **{case.id: ("=1 year [1]", tuple(case.gold))}))
        self.sheet, self.key = case_review.comparison(self.questions, answers, seed=5)
        self.rows = list(csv.DictReader(io.StringIO(self.sheet)))

    def signed(self, row, **changes):
        out = io.StringIO(); w = csv.DictWriter(out, self.rows[0]); w.writeheader()
        w.writerow(dict(row, **dict(dict(claims_supported="yes", reviewer="M. K.", reviewed_at="2026-12-30", signature=case_review.SIGNATURE), **changes)))
        return out.getvalue()

    def test_nothing_in_the_sheet_tells_the_versions_apart(self):
        self.assertEqual(len(self.rows), 25)                                     # Equal answers are judged once.
        self.assertNotIn(self.case, self.sheet); self.assertNotIn(",new", self.sheet)
        self.assertNotEqual([self.key[r["row"]]["case"] for r in self.rows], sorted(self.key[r["row"]]["case"] for r in self.rows))
        self.assertTrue(any(r["answer"] == "'=1 year [1]" for r in self.rows))   # A spreadsheet must not run it.

    def test_only_signed_rows_of_people_count(self):
        row = next(r for r in self.rows if "1 year" in r["answer"])
        self.assertEqual(case_review.count_answers(self.key, [self.sheet])["new"]["reviewed"], 0)
        found = case_review.count_answers(self.key, [self.signed(row, claims_supported="no")])
        self.assertEqual((found["new"]["reviewed"], found["new"]["unsupported"], found["old"]["reviewed"]), (1, 1, 0))
        for changes in (dict(reviewer="an AI agent"), dict(signature=""), dict(claims_supported="maybe"), dict(answer="other"), dict(reviewer="")):
            with self.assertRaises(ValueError):
                case_review.count_answers(self.key, [self.signed(row, **changes)])

    def test_public_passages_name_their_licence(self):
        self.assertTrue(all("CC BY 4.0" in p["source"] for p in case_review.provenance(self.questions)))
        manifest = json.loads((FOLDER / "public1.manifest.json").read_text("utf-8"))
        self.assertEqual({p["passage"].split(":")[-1] for p in manifest["passages"]}, {p["passage"].split(":")[-1] for p in case_review.provenance(self.questions)})
