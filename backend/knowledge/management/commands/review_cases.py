"""Operator command: write a review package for a question set, or count signed sheets. Uses no model and no database."""
import csv
import json
from hashlib import sha256
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ... import case_review
from ...reliability_sets import FOLDER, NAMES, load


class Command(BaseCommand):
    help = "Write sheets on which people check test questions, or count the signed ones."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--questions", choices=[n for n in NAMES if n != "regression"], required=True)
        what = parser.add_mutually_exclusive_group(required=True)
        what.add_argument("--package", type=Path, help="New folder for the sheet, the sources and the instructions")
        what.add_argument("--count", type=Path, nargs="+", help="Signed sheets")

    def handle(self, questions, package, count, **options):
        chosen, seal = load(questions), sha256((FOLDER / f"{questions}.txt").read_bytes()).hexdigest()
        if count:
            try:
                self.stdout.write(json.dumps(case_review.count(chosen, seal, [p.read_text("utf-8") for p in count]), indent=1))
            except (ValueError, KeyError) as error:
                raise CommandError(str(error)) from error
            return
        if package.exists():
            raise CommandError("The folder already exists. Choose a new one, so no filled sheet is overwritten.")
        package.mkdir(parents=True)
        (package / "sheet.csv").write_text(case_review.sheet(chosen, seal), "utf-8-sig")
        with (package / "sources.csv").open("w", encoding="utf-8-sig", newline="") as target:
            rows = csv.DictWriter(target, ("passage", "kind", "sha256", "source"))
            rows.writeheader()
            rows.writerows(case_review.provenance(chosen))
        (package / "README.txt").write_text(
            "Give each reviewer a copy of sheet.csv. They work alone and do not see any system's answers.\n"
            "For each case: does the evidence state the expected facts, and is the question fair? If a refusal is expected, is the reason right?\n"
            f'Fill in decision ({", ".join(case_review.DECISIONS)}), reviewer, reviewed_at (2026-12-31) and signature: {case_review.SIGNATURE}\n'
            "Do not change the other columns. Leave rows empty that you did not check: they count as not reviewed.\n", "utf-8")
        self.stdout.write(f"{len(chosen.cases)} cases written to {package}. Human reviews so far: 0")
