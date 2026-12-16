import math
from unittest import TestCase
from .retrieval_metrics import score_ranking, summarize
from .keyword_query import content_terms
from .retrieval_benchmark import normalize_dataset, fingerprint


class RetrievalMetricsTests(TestCase):
    def test_rank_metrics(self):
        r=score_ranking([9,2,4],[2,4,5],4)
        self.assertEqual(r['precision_at_k'],.5)
        self.assertEqual(r['recall_at_k'],2/3)
        self.assertEqual(r['mrr'],.5)
        self.assertAlmostEqual(r['ndcg_at_k'],(1/math.log2(3)+.5)/(1+1/math.log2(3)+.5))
        self.assertEqual(r['returned_precision'],2/3)

    def test_empty(self):
        self.assertIsNone(score_ranking([],[],8)['recall_at_k'])
        self.assertTrue(score_ranking([],[],8)['empty_correct'])
        self.assertFalse(score_ranking([1],[],8)['empty_correct'])
        self.assertEqual(score_ranking([],[1],8)['recall_at_k'],0)

    def test_invalid(self):
        for ranked,labels,k in [([1,1],[1],2),([1],[1,1],2),([True],[1],2),([1],[1],0)]:
            with self.assertRaises(ValueError): score_ranking(ranked,labels,k)

    def test_summary(self):
        rows=[dict(retrieval_ms=v,recall_at_k=r) for v,r in [(1,0.),(2,None),(100,1.)]]
        s=summarize(rows)
        self.assertEqual(s['median_ms'],2)
        self.assertEqual(s['p95_ms'],100)
        self.assertEqual(s['recall_at_k'],.5)
        self.assertEqual(s['recall_at_k_n'],2)
        self.assertIsNone(s['ndcg_at_k'])

    def test_terms(self):
        self.assertEqual(content_terms('Which authentication service does Project Atlas use?'),['authentication','service','project','atlas'])
        self.assertEqual(content_terms('What is it?'),[])
        self.assertEqual(len(content_terms(' '.join('term'+str(i) for i in range(50)))),12)

    def test_dataset(self):
        d={'document_ids':[9],'settings':{},'cases':[{'id':'a','question':'Atlas?','relevant_chunk_ids':[45]}]}
        n=normalize_dataset(d)
        self.assertEqual(n['settings']['top_k'],8)
        self.assertEqual(fingerprint(n),fingerprint(normalize_dataset(d)))
        with self.assertRaises(ValueError): normalize_dataset(dict(d,document_ids=None))
        with self.assertRaises(ValueError): normalize_dataset(dict(d,cases=d['cases']*2))
        with self.assertRaises(ValueError): normalize_dataset(dict(d,settings={'owner':'b'}))
