"""The judge comparison: fixed lists, stages, and nothing downloaded. The model is a fake."""
import json
import tempfile
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from .management.commands import compare_judges
from .models import KnowledgeDocument
from .research_integration_test import ResearchCase, vector


class PairTests(TestCase):
    def test_every_language_has_the_same_pairs(self):
        rows = list(compare_judges.pairs())
        kinds = [[(r["kind"], r["right"]) for r in rows if r["language"] == l] for l in ("en", "zh", "ja", "ko")]
        self.assertEqual(len(kinds[0]), 10)
        self.assertTrue(all(k == kinds[0] for k in kinds))

    def test_the_first_failing_step(self):
        ask = lambda category, *state: compare_judges.stage(SimpleNamespace(category=category), *state)
        self.assertEqual(ask("linked", True, [False, True], True, True), "correct")
        self.assertEqual(ask("linked", False, [False], None, False), "evidence_not_found")
        self.assertEqual(ask("linked", True, [False], None, False), "no_valid_chain")
        self.assertEqual(ask("linked", True, [True], None, False), "valid_chain_rejected")
        self.assertEqual(ask("linked", True, [True], False, False), "wrong_chain_accepted")
        self.assertEqual(ask("linked", True, [True], True, False), "suppressed_later")
        self.assertEqual(ask("broken_link", True, [False], False, False), "wrong_chain_accepted")
        self.assertEqual(ask("broken_link", True, [False], None, True), "correct")

    def test_refusing_everything_shows_as_missing_coverage(self):
        rows = [dict(answerable=True, accepted=False, right=False, possible=True), dict(answerable=False, accepted=False, right=False, possible=False)]
        shown = compare_judges.Command.questions(rows)
        self.assertEqual((shown["right"], shown["answerable"], shown["false_answers"]), (0, 1, 0))


class CommandTests(ResearchCase):
    def run_command(self, judges, says, **options):
        out = StringIO()
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder), patch.object(compare_judges, "installed", return_value={"small": "abc"}), \
                patch.object(compare_judges, "judge", return_value=says), patch.object(compare_judges, "model_memory_mb", return_value=900), \
                patch("knowledge.ingest.embed", side_effect=lambda texts: [vector(t) for t in texts]), \
                patch("knowledge.ingest.config", return_value=("ollama", "test")):
            call_command("compare_judges", sets=["development3"], judges=judges, every=12, stdout=out, stderr=StringIO(), **options)
        return json.loads(out.getvalue())

    def test_judges_see_the_same_lists_and_a_missing_one_is_pending(self):
        seen = []
        report = self.run_command(["rules", "small", "absent"], lambda prompt: seen.append(prompt) or .9)
        self.assertEqual(report["judges"]["absent"], dict(status="pending", reason="not installed"))
        self.assertEqual((report["judges"]["small"]["digest"], report["judges"]["small"]["strict"]["peak_model_memory_mb"]), ("abc", 900))
        rules, small = report["judges"]["rules"]["none"]["questions"], report["judges"]["small"]["open"]["questions"]
        self.assertEqual((rules["answerable"], rules["unanswerable"]), (small["answerable"], small["unanswerable"]))
        self.assertGreater(report["judges"]["small"]["open"]["pairs"]["near_miss"]["false_accepts"], 0)   # It says yes to everything.
        self.assertFalse([p for p in seen if "yes |" in p or "correct" in p.lower()])
        self.assertFalse(KnowledgeDocument.objects.exists())

    def test_the_trace_works_with_and_without_the_route(self):
        def generator(question, owner, ids):
            generate = lambda prompt, scored=False: .9
            generate.scores = True
            return generate, {}
        for routing in "01":
            with patch.object(compare_judges.ai_search, "generator", generator), patch.dict("os.environ", RAG_RESEARCH_ROUTING=routing), patch("knowledge.evidence_reader.calibrated", return_value=True), \
                    patch("knowledge.evidence_reader.Reader.closest", lambda reader, question, texts: [.7] * len(texts)):
                report = self.run_command(["rules"], None, trace=True)
            self.assertEqual(sum(report["first_failure"].values()), sum(report["judges"]["rules"]["none"]["questions"][k] for k in ("answerable", "unanswerable")))

    def test_a_model_without_probabilities_is_an_error_not_a_refusal(self):
        with self.assertRaisesRegex(CommandError, "probabilities"):
            self.run_command(["small"], lambda prompt: None)
