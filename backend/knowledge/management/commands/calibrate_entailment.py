"""Trusted operator command. Measures a local model on labelled claims before it may be used."""
import json
import time

from django.core.management.base import BaseCommand

from ...entailment import MIN_CASES, MIN_PRECISION, Verifier, metered
from ...entailment_cases import CASES


def measure(verifier):
    rows = [dict(case, got=verifier.check(case["claim"], case["passage"])) for case in CASES]
    accepted = [r for r in rows if r["got"] == "supported"]
    correct = sum(r["label"] == "supported" for r in accepted)
    return dict(
        cases=len(rows), accuracy=round(sum(r["got"] == r["label"] for r in rows) / len(rows), 3), accepted=len(accepted),
        # No accepted claim means nothing was shown to work, so it does not pass.
        supported_precision=round(correct / len(accepted), 3) if accepted else 0.0,
        supported_recall=round(correct / sum(r["label"] == "supported" for r in rows), 3),
        contradictions_found=sum(r["got"] == r["label"] == "contradicted" for r in rows),
        wrongly_accepted=[r["claim"] for r in accepted if r["label"] != "supported"])


class Command(BaseCommand):
    help = "Measure a local model as a claim verifier and optionally write the calibration record"

    def add_arguments(self, parser):
        parser.add_argument("--model", required=True)
        parser.add_argument("--owner", default="calibration")
        parser.add_argument("--write", help="Record file, then set RAG_ENTAILMENT_CALIBRATION to it")

    def handle(self, model, owner, write, **options):
        start = time.perf_counter()
        result = measure(Verifier(metered(model, owner)))
        result["seconds"] = round(time.perf_counter() - start, 1)
        result["passed"] = result["cases"] >= MIN_CASES and result["supported_precision"] >= MIN_PRECISION
        text = json.dumps(dict(labels="synthetic", models={model: result}), ensure_ascii=False, indent=2)
        self.stdout.write(text)
        if write:
            with open(write, "w", encoding="utf-8") as file:
                file.write(text + "\n")
