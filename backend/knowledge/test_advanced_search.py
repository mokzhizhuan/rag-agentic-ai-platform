import json
import unittest
from unittest.mock import patch
from .advanced_search import features, rank_pool, multilingual_search
from .benchmark_suite import offline, report


class AdvancedTests(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(features("ＡＢＣ"), {"abc"})
        for term in ("退货", "返品", "반품"):
            self.assertIn(term, features(term + "期限"))

    def test_empty(self):
        pool = dict(semantic=[], keyword=[], candidates=[])
        self.assertEqual(rank_pool("empty", pool)["advanced"], [])

    def test_diversity(self):
        pool = dict(semantic=[1, 2, 3], keyword=[], candidates=[
            dict(chunk_id=i, text=t) for i, t in enumerate(
                ["return deadline", "return deadline", "return receipt"], 1)])
        hits = rank_pool("return", pool)["advanced"]
        self.assertEqual([h["chunk_id"] for h in hits], [1, 3])
        self.assertNotIn("selection_rank", pool["candidates"][0])

    def test_invalid(self):
        with self.assertRaises(ValueError):
            rank_pool("query", {}, weight=float("nan"))
        with self.assertRaises(ValueError):
            multilingual_search("query", "owner", translations=["x"]*4)

    @patch(__package__ + ".advanced_search.search")
    def test_translated_scope(self, search):
        search.side_effect = [{"advanced": [{"chunk_id": i} for i in ids]}
                              for ids in ([1, 2], [3, 2])]
        hits = multilingual_search("退货", "owner", translations=["returns", "returns"],
                                   document_ids=[7], metadata_filters={"tag": "a"})
        self.assertEqual(hits[0]["chunk_id"], 2)
        self.assertEqual(search.call_count, 2)
        for call in search.call_args_list:
            self.assertEqual(call.args[1], "owner")
            self.assertEqual(call.kwargs["document_ids"], [7])
            self.assertEqual(call.kwargs["metadata_filters"], {"tag": "a"})

    def test_suite(self):
        result = json.loads(report(offline, "test"))
        self.assertEqual(len(result["details"]), 30)
        self.assertEqual(len(result["summary"]), 5)
        for row in result["details"][20:]:
            for mode in result["summary"]:
                self.assertTrue(all(n.startswith("bench-en-") for n in row[mode]["files"]))
