import unittest
from copy import deepcopy
from .adaptive_top_k import select_adaptive


def rows(scores):
    return [{'chunk_id': i, 'rerank_score': s, 'text': 'original'} for i, s in enumerate(scores, 1)]


class AdaptiveTopKTests(unittest.TestCase):
    def test_complexity(self):
        data = rows([0.8]*8)
        for q, count in [('Which database?', 3), ('How does it work?', 5), ('Explain entire architecture', 8)]:
            self.assertEqual(len(select_adaptive(q, data)[0]), count)

    def test_query_count(self):
        self.assertEqual(len(select_adaptive('Which database?', rows([0.8]*8), query_count=3)[0]), 8)

    def test_gap_soft_minimum(self):
        selected, info = select_adaptive('Which database?', rows([0.9, 0.5, 0.49]))
        self.assertEqual(len(selected), 1)
        self.assertEqual(info['reason'], 'score_gap')

    def test_empty_and_short(self):
        for data in ([], rows([0.8])):
            self.assertEqual(select_adaptive('Which database?', data)[0], data)

    def test_bounds(self):
        self.assertEqual(len(select_adaptive('Entire architecture?', rows([0.8]*8), top_k=4)[0]), 4)
        self.assertEqual(len(select_adaptive('Which database?', rows([0.8]*8), min_k=5)[0]), 5)

    def test_invalid(self):
        for opts in ({'top_k':9}, {'min_k':True}, {'score_gap':float('nan')}, {'query_count':0}):
            with self.assertRaises(ValueError):
                select_adaptive('Which database?', [], **opts)
        for data in (rows([0.2, 0.8]), rows([float('nan')]), rows([1.1]), [rows([0.5])[0]]*2):
            with self.assertRaises(ValueError):
                select_adaptive('Which database?', data)

    def test_evidence_preserved(self):
        data = rows([0.8]*8)
        before = deepcopy(data)
        selected, info = select_adaptive('Which database?', data)
        self.assertEqual(data, before)
        self.assertEqual(selected, before[:3])
        self.assertEqual(info['selected_k'], 3)
