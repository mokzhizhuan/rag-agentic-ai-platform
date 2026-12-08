import unittest
from .multi_query import merge_query_rankings


def row(pk, text='bluebird'):
    return dict(chunk_id=pk, document_id=1, filename='test.txt', page=1,
                chunk_index=pk, text=text, rrf_score=0.02, fused_rank=1)


class MultiQueryRankingTests(unittest.TestCase):
    def test_cross_query_fusion(self):
        result = merge_query_rankings([[row(1), row(2)], [row(2), row(3)]])
        self.assertEqual([r['chunk_id'] for r in result], [2, 1, 3])
        self.assertAlmostEqual(result[0]['rrf_score'], 1/62 + 1/61)
        self.assertEqual(result[0]['query_hits'], [{'query_index': 1, 'rank': 2}, {'query_index': 2, 'rank': 1}])

    def test_tie(self):
        self.assertEqual([r['chunk_id'] for r in merge_query_rankings([[row(2)], [row(1)]])], [1, 2])

    def test_empty(self):
        self.assertEqual(merge_query_rankings([[], []]), [])

    def test_preserves_evidence(self):
        original = row(1)
        result = merge_query_rankings([[original]])[0]
        self.assertEqual(result['text'], original['text'])
        self.assertEqual(result['first_hit']['rrf_score'], original['rrf_score'])
        self.assertNotIn('first_hit', original)

    def test_conflicting_evidence(self):
        with self.assertRaises(ValueError):
            merge_query_rankings([[row(1)], [row(1, 'changed')]])

    def test_duplicate_in_query(self):
        with self.assertRaises(ValueError):
            merge_query_rankings([[row(1), row(1)]])

    def test_budget_and_options(self):
        for rankings, constant in [([[]]*6, 60), ([[row(i) for i in range(121)]], 60), ([], 0)]:
            with self.assertRaises(ValueError):
                merge_query_rankings(rankings, rank_constant=constant)
