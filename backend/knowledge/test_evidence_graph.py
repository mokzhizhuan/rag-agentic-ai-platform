import unittest
from unittest.mock import patch
from . import evidence_graph as graph


def hit(pk, text, doc=None):
    return dict(chunk_id=pk, document_id=doc or pk, text=text, filename=f"{pk}.txt",
                chunk_index=0)


class GraphTests(unittest.TestCase):
    def setUp(self):
        mock = patch.object(graph, "search")
        self.search = mock.start()
        self.addCleanup(mock.stop)
        self.search.return_value = {"advanced": []}

    def test_languages(self):
        for q in ("What ships and when is delivery?", "退货？收据？", "期限そして料金",
                  "배송 그리고 반품"):
            self.assertEqual(len(graph.decompose(q)), 2)

    def test_bound(self):
        graph.retrieve_graph("aa;bb;cc;dd;ee", "u")
        self.assertEqual(self.search.call_count, 1)

    def test_validation(self):
        for options in (dict(top_k=True), dict(entities="abc"), dict(entities=["a"])):
            with self.assertRaises(ValueError):
                graph.retrieve_graph("test", "u", **options)
        with self.assertRaises(ValueError):
            graph.retrieve_graph("test", "")
        self.search.assert_not_called()

    def test_bridge(self):
        self.search.side_effect = [
            {"advanced": [hit(1, "Order uses SKU-42")]},
            {"advanced": [hit(2, "SKU-42 ships Friday")]}]
        result = graph.retrieve_graph("Which item? When does it ship?", "u",
                                      document_ids=[1, 2], metadata_filters={"tag": "a"})
        self.assertEqual(result["document_count"], 2)
        self.assertEqual(result["links"], [dict(left=1, right=2, entities=["sku-42"])])
        self.assertEqual(result["uncovered"], [])
        for call in self.search.call_args_list:
            self.assertEqual(call.args[1], "u")
            self.assertEqual(call.kwargs["document_ids"], [1, 2])
            self.assertEqual(call.kwargs["metadata_filters"], {"tag": "a"})

    def test_graph_changes_order(self):
        self.search.return_value = {"advanced": [
            hit(1, "other"), hit(2, "订单详情"), hit(3, "订单发货")]}
        result = graph.retrieve_graph("订单", "u", entities=["订单"], top_k=2)
        self.assertEqual([e["chunk_id"] for e in result["evidence"]], [2, 3])

    def test_empty(self):
        self.assertEqual(graph.retrieve_graph("nothing", "u")["uncovered"], [0])

    def test_scope(self):
        self.search.return_value = {"advanced": [hit(9, "outside")]}
        with self.assertRaises(ValueError):
            graph.retrieve_graph("test", "u", document_ids=[1])

    def test_dedup(self):
        self.search.return_value = {"advanced": [hit(1, "SKU"), hit(1, "SKU")]}
        result = graph.retrieve_graph("first? second?", "u")
        self.assertEqual(len(result["evidence"]), 1)
        self.assertEqual(result["evidence"][0]["clauses"], [0, 1])

    def test_no_self_link(self):
        self.search.return_value = {"advanced": [hit(1, "SKU"), hit(2, "SKU", 1)]}
        self.assertFalse(graph.retrieve_graph("test", "u")["links"])

    def test_truncation(self):
        self.search.side_effect = [{"advanced": [hit(i, "SKU")]} for i in (1, 2)]
        result = graph.retrieve_graph("first? second?", "u", top_k=1)
        self.assertEqual(result["links"], [])
        self.assertEqual(result["uncovered"], [1])
