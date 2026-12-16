from unittest.mock import patch
from django.test import TestCase
from .hybrid import retrieve_candidates
from .models import KnowledgeChunk, KnowledgeDocument
from .retrieval import RetrievalError


class HybridTests(TestCase):
    def setUp(self):
        p = patch('knowledge.hybrid.config', return_value=('ollama', 'test'))
        p.start(); self.addCleanup(p.stop)
        p = patch('knowledge.hybrid.embed', return_value=[[1., 0., 0.]])
        self.embed = p.start(); self.addCleanup(p.stop)

    def chunk(self, owner, text, vector, **kwargs):
        fields = dict(owner_sub=owner, filename='test.txt', byte_size=10,
                      status='ready', embedding_provider='ollama', embedding_model='test')
        fields.update(kwargs)
        doc = KnowledgeDocument.objects.create(**fields)
        return KnowledgeChunk.objects.create(document=doc, index=0, text=text, embedding=vector)

    def test_union_and_scope(self):
        a = self.chunk('a', 'bluebird', [1., 0., 0.])
        b = self.chunk('a', 'bluebird', [0., 1., 0.])
        c = self.chunk('a', 'different text', [1., 0., 0.])
        self.chunk('b', 'bluebird', [1., 0., 0.])
        self.chunk('a', 'bluebird', [1., 0., 0.], status='processing')
        self.chunk('a', 'bluebird', [1., 0., 0.], embedding_model='other')
        result = retrieve_candidates('bluebird', 'a')
        self.assertEqual(set(result['semantic']), {a.pk, c.pk})
        self.assertEqual(set(result['keyword']), {a.pk, b.pk})
        self.assertEqual({x['chunk_id'] for x in result['candidates']}, {a.pk,b.pk,c.pk})
        self.assertEqual(len(result['candidates']), 3)

    def test_mixed_dimensions(self):
        a = self.chunk('a', 'bluebird', [1., 0.])
        result = retrieve_candidates('bluebird', 'a')
        self.assertEqual(result['semantic'], [])
        self.assertEqual(result['keyword'], [a.pk])

    def test_unauthorized_scope(self):
        a = self.chunk('b', 'bluebird', [1., 0., 0.])
        with self.assertRaises(RetrievalError):
            retrieve_candidates('bluebird', 'a', document_ids=[a.document_id])
        self.embed.assert_not_called()

    def test_empty_collection(self):
        self.assertEqual(retrieve_candidates('bluebird', 'a')['candidates'], [])
        self.embed.assert_not_called()

    def test_explicit_scope(self):
        a = self.chunk('a', 'bluebird', [1., 0., 0.])
        self.chunk('a', 'bluebird', [1., 0., 0.])
        result = retrieve_candidates('bluebird', 'a', document_ids=[a.document_id])
        self.assertEqual(result['semantic'], [a.pk])
        self.assertEqual(result['keyword'], [a.pk])

    def test_invalid_configuration(self):
        for options in ({'candidate_limit': 0}, {'min_similarity': float('nan')}, {'document_ids': []}):
            with self.assertRaises(RetrievalError):
                retrieve_candidates('bluebird', 'a', **options)
        self.embed.assert_not_called()

    def test_fused_retrieval_and_scope(self):
        from .hybrid import retrieve_fused
        both = self.chunk('a', 'bluebird', [1., 0., 0.])
        self.chunk('a', 'bluebird', [0., 1., 0.])
        self.chunk('a', 'different', [1., 0., 0.])
        other = self.chunk('b', 'bluebird', [1., 0., 0.])
        result = retrieve_fused('bluebird', 'a', top_k=1)
        self.assertEqual(result['passages'][0]['chunk_id'], both.pk)
        self.assertEqual(result['candidate_count'], 3)
        self.assertEqual(result['selected_count'], 1)
        with self.assertRaises(RetrievalError):
            retrieve_fused('bluebird', 'a', document_ids=[other.document_id])

    def test_invalid_fusion_configuration(self):
        from .hybrid import retrieve_fused
        with self.assertRaises(RetrievalError):
            retrieve_fused('bluebird', 'a', rank_constant=0)
        self.embed.assert_not_called()

    def test_reranked_retrieval_scope(self):
        from .hybrid import retrieve_reranked
        a = self.chunk('a', 'bluebird code', [1., 0., 0.])
        self.chunk('a', 'other', [1., 0., 0.])
        other = self.chunk('b', 'bluebird code', [1., 0., 0.])
        result = retrieve_reranked('bluebird code', 'a', top_k=1)
        self.assertEqual(result['passages'][0]['chunk_id'], a.pk)
        self.assertEqual(result['reranked_count'], 2)
        self.assertEqual(result['selected_count'], 1)
        with self.assertRaises(RetrievalError):
            retrieve_reranked('bluebird code', 'a', document_ids=[other.document_id])

    def test_invalid_reranking_options(self):
        from .hybrid import retrieve_reranked
        with self.assertRaises(RetrievalError):
            retrieve_reranked('bluebird', 'a', relevance_weight=2)
        self.embed.assert_not_called()
