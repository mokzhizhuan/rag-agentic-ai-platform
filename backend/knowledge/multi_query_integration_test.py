from unittest.mock import patch
from django.test import TestCase
from .models import KnowledgeDocument, KnowledgeChunk
from .multi_query import retrieve_multi_query
from .retrieval import RetrievalError


class MultiQueryIntegrationTests(TestCase):
    def setUp(self):
        p = patch('knowledge.hybrid.config', return_value=('ollama', 'test'))
        p.start(); self.addCleanup(p.stop)
        p = patch('knowledge.hybrid.embed', return_value=[[1., 0., 0.]])
        self.embed = p.start(); self.addCleanup(p.stop)

    def chunk(self, owner, text):
        doc = KnowledgeDocument.objects.create(owner_sub=owner, filename='test.txt',
            byte_size=10, status='ready', embedding_provider='ollama', embedding_model='test')
        return KnowledgeChunk.objects.create(document=doc, index=0, text=text, embedding=[1., 0., 0.])

    def test_scope_and_deduplication(self):
        a = self.chunk('a', 'bluebird database')
        self.chunk('a', 'other database')
        self.chunk('b', 'bluebird database')
        result = retrieve_multi_query('What is bluebird? And which database?', 'a', document_ids=[a.document_id])
        self.assertEqual(result['query_plan']['query_count'], 3)
        self.assertEqual(self.embed.call_count, 3)
        self.assertEqual([r['chunk_id'] for r in result['passages']], [a.pk])
        self.assertEqual(len(result['passages'][0]['query_hits']), 3)

    def test_unauthorized_scope(self):
        other = self.chunk('b', 'bluebird')
        with self.assertRaises(RetrievalError):
            retrieve_multi_query('bluebird', 'a', document_ids=[other.document_id])
        self.embed.assert_not_called()

    def test_invalid_budget(self):
        with self.assertRaises(RetrievalError):
            retrieve_multi_query('bluebird', 'a', max_queries=5, candidate_limit=20)
        self.embed.assert_not_called()

    def test_failure_aborts(self):
        self.chunk('a', 'bluebird')
        self.embed.side_effect = [[[1., 0., 0.]], RuntimeError('provider unavailable')]
        with self.assertRaises(RetrievalError):
            retrieve_multi_query('What is bluebird? And which database?', 'a')
        self.assertEqual(self.embed.call_count, 2)

    def test_empty(self):
        result = retrieve_multi_query('bluebird', 'a')
        self.assertEqual(result['passages'], [])
        self.embed.assert_not_called()
