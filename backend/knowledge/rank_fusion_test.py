import unittest
from copy import deepcopy
from .rank_fusion import fuse_candidates


def fixture(semantic, keyword):
    return {'semantic': semantic, 'keyword': keyword,
            'candidates': [{'chunk_id': pk, 'text': str(pk)}
                           for pk in dict.fromkeys(semantic + keyword)]}


class RankFusionTests(unittest.TestCase):
    def test_combined_ranking_and_scores(self):
        rows = fuse_candidates(fixture([1, 2, 3], [2, 4, 1]))
        self.assertEqual([r['chunk_id'] for r in rows], [2, 1, 4, 3])
        self.assertAlmostEqual(rows[0]['rrf_score'], 1/62 + 1/61)
        self.assertEqual((rows[0]['semantic_rank'], rows[0]['keyword_rank']), (2, 1))
        self.assertEqual([r['fused_rank'] for r in rows], [1, 2, 3, 4])

    def test_single_source_and_empty(self):
        self.assertEqual(fuse_candidates(fixture([], [])), [])
        self.assertEqual([r['chunk_id'] for r in fuse_candidates(fixture([], [3, 1]))], [3, 1])

    def test_exact_tie_break(self):
        rows = fuse_candidates(fixture([9, 2], [2, 9]))
        self.assertEqual([r['chunk_id'] for r in rows], [2, 9])
        self.assertEqual(rows[0]['rrf_score'], rows[1]['rrf_score'])

    def test_duplicate_rank_not_counted_twice(self):
        rows = fuse_candidates(fixture([1, 1, 2], []))
        self.assertAlmostEqual(rows[0]['rrf_score'], 1/61)
        self.assertEqual(rows[1]['semantic_rank'], 3)

    def test_config_and_top_k(self):
        result = fixture([1, 2], [2, 1])
        rows = fuse_candidates(result, rank_constant=10, top_k=1)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]['rrf_score'], 1/11 + 1/12)
        for opts in ({'rank_constant': 0}, {'rank_constant': True}, {'rank_constant': 1001}, {'top_k': 0}, {'top_k': 121}, {'top_k': 1.5}):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                fuse_candidates(result, **opts)

    def test_original_evidence_unchanged(self):
        result = fixture([1], [1, 2])
        before = deepcopy(result)
        rows = fuse_candidates(result)
        self.assertEqual(result, before)
        self.assertEqual(rows[0]['text'], '1')

    def test_inconsistent_evidence_rejected(self):
        for result in ({'semantic': [1], 'keyword': [], 'candidates': []},
                       {'semantic': [], 'keyword': [], 'candidates': [{'chunk_id': 1}]},
                       {'semantic': [1], 'keyword': [], 'candidates': [{'chunk_id': 1}, {'chunk_id': 1}]}):
            with self.assertRaises(ValueError):
                fuse_candidates(result)
