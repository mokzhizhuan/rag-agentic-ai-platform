import json
import unittest
from .benchmark_cases import CASES, DOCS, evaluate


class BenchmarkTests(unittest.TestCase):
    def test_fixture(self):
        self.assertEqual(len(CASES), 30)
        self.assertEqual(len(DOCS), 16)
        self.assertEqual(sum(not gold for _, _, gold in CASES), 4)
        self.assertTrue(all(gold <= {v[1] for v in DOCS.values()} for _, _, gold in CASES))

    def test_empty(self):
        stats = json.loads(evaluate(lambda *_: []))["summary"]["baseline"]["all"]
        self.assertEqual(stats["recall_at_2"], 0)
        self.assertEqual(stats["correct_abstentions"], 4)

    def test_duplicate_credit(self):
        report = json.loads(evaluate(lambda *_: ["bench-en-0.txt", "bench-en-1.txt"]))
        self.assertEqual(report["details"][2]["mmr"]["recall"], 0.5)
        self.assertTrue(report["details"][2]["mmr"]["duplicate"])

    def test_scope(self):
        calls = []
        evaluate(lambda q, mode, cross: calls.append(cross) or [])
        self.assertEqual(calls, [False]*40 + [True]*20)
