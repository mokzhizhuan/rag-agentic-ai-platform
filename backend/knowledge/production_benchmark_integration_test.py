import json
from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import TransactionTestCase

from . import ml_search
from .models import KnowledgeChunk, KnowledgeDocument


class ProductionBenchmarkTests(TransactionTestCase):
    def setUp(self):
        ml_search.reset()
        for target in ("embeddings", "hybrid", "ml_search", "graph_store"):
            p = patch(f"knowledge.{target}.config", return_value=("ollama", "test")); p.start(); self.addCleanup(p.stop)
        p = patch("knowledge.ml_search.embed", side_effect=lambda t: [[1., 0.]]*len(t)); p.start(); self.addCleanup(p.stop)
        self.doc = KnowledgeDocument.objects.create(owner_sub="a", filename="f", byte_size=1, status="ready",
                                                    embedding_provider="ollama", embedding_model="test")
        KnowledgeChunk.objects.create(document=self.doc, index=0, text="The coolant pump report.", embedding=[1., 0.])

    def run_command(self, **options):
        out = StringIO()
        options = dict(owner="a", documents=[self.doc.pk], question=["coolant pump report"], requests=4,
                       concurrency=[1, 2], modes=["ml", "agent"], stdout=out, **options)
        try:
            call_command("benchmark_production", **options)
        finally:
            self.report = json.loads(out.getvalue()) if out.getvalue() else None
        return self.report

    def test_measures_each_mode_and_concurrency(self):
        report = self.run_command()
        self.assertEqual({(r["mode"], r["cache"], r["concurrency"]) for r in report["results"]},
                         {(m, c, n) for m in ("ml", "agent") for c, n in (("cold", 1), ("warm", 1), ("warm", 2))})
        for row in report["results"]:
            self.assertEqual((row["requests"], row["errors"]), (4, 0))
            self.assertGreaterEqual(row["p95_ms"], row["p50_ms"])
        self.assertTrue(report["passed"])

    def test_missed_target_fails_the_command(self):
        with self.assertRaises(CommandError):
            self.run_command(max_p95_ms=0.0001)
        self.assertFalse(self.report["passed"])

    def test_errors_fail_the_command(self):
        with patch("knowledge.ml_search.search", side_effect=RuntimeError), self.assertRaises(CommandError):
            self.run_command()
        self.assertGreater(self.report["results"][0]["errors"], 0)
