from unittest import TestCase
from .reranking import rerank_passages


def row(pk, text, score=0.02, rank=1):
    return dict(chunk_id=pk, text=text, rrf_score=score, fused_rank=rank,
                document_id=pk, page=2)


class RerankingTests(TestCase):
    def test_relevance_promotes_exact_phrase(self):
        rows = [row(1, 'bluebird other code', rank=1), row(2, 'bluebird code', rank=2)]
        self.assertEqual(rerank_passages('bluebird code', rows)[0]['chunk_id'], 2)

    def test_zero_weight_preserves_fusion(self):
        rows = [row(1, 'other', .03), row(2, 'bluebird', .02, 2)]
        self.assertEqual(rerank_passages('bluebird', rows, relevance_weight=0)[0]['chunk_id'], 1)

    def test_evidence_unchanged(self):
        original = row(1, 'BLUEBIRD code')
        result = rerank_passages('bluebird code', [original])[0]
        self.assertEqual({k: result[k] for k in original}, original)
        self.assertNotIn('rerank_score', original)
        self.assertTrue(result['exact_phrase'])

    def test_empty_and_top_k(self):
        self.assertEqual(rerank_passages('bluebird', []), [])
        self.assertEqual(len(rerank_passages('bluebird', [row(1, 'a'), row(2, 'b')], top_k=1)), 1)

    def test_token_boundary(self):
        result = rerank_passages('bird', [row(1, 'bluebird')])[0]
        self.assertEqual(result['term_coverage'], 0)
        self.assertFalse(result['exact_phrase'])

    def test_invalid_options(self):
        for options in ({'top_k': 0}, {'top_k': True}, {'relevance_weight': float('nan')}, {'relevance_weight': 2}):
            with self.assertRaises(ValueError):
                rerank_passages('bluebird', [], **options)

    def test_invalid_evidence(self):
        for rows in ([row(1, 'a'), row(1, 'b')], [row(1, 'a', float('nan'))]):
            with self.assertRaises(ValueError):
                rerank_passages('bluebird', rows)

    def test_tie_break(self):
        rows = [row(2, 'bluebird', rank=2), row(1, 'bluebird', rank=1)]
        self.assertEqual([r['chunk_id'] for r in rerank_passages('bluebird', rows)], [1, 2])
