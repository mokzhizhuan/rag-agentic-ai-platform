from unittest.mock import patch
from django.test import TestCase
from .models import KnowledgeDocument, KnowledgeChunk
from .multi_query import retrieve_multi_query
from .compression import retrieve_compressed
from .retrieval import RetrievalError


class AdaptiveIntegrationTests(TestCase):
    def setUp(self):
        p = patch('knowledge.hybrid.config', return_value=('ollama', 'test'))
        p.start(); self.addCleanup(p.stop)
        p = patch('knowledge.hybrid.embed', return_value=[[1., 0., 0.]])
        self.embed = p.start(); self.addCleanup(p.stop)

    def chunk(self, owner='a', filename='test.txt'):
        doc = KnowledgeDocument.objects.create(owner_sub=owner, filename=filename,
            byte_size=10, status='ready', embedding_provider='ollama', embedding_model='test')
        return KnowledgeChunk.objects.create(document=doc, index=0, text='bluebird database', embedding=[1.,0.,0.])

    def test_fixed_default_and_adaptive(self):
        for _ in range(8): self.chunk()
        fixed = retrieve_multi_query('bluebird database', 'a')
        result = retrieve_multi_query('bluebird database', 'a', adaptive=True)
        self.assertEqual(len(fixed['passages']), 8)
        self.assertNotIn('adaptive_selection', fixed)
        self.assertEqual(result['passages'], fixed['passages'][:3])

    def test_scope_and_compression(self):
        row = self.chunk(filename='allowed.txt')
        self.chunk(owner='b', filename='allowed.txt')
        self.chunk(filename='other.txt')
        result = retrieve_compressed('bluebird database', 'a', adaptive=True,
            metadata_filters={'filename':'allowed.txt'}, max_chars=10)
        self.assertEqual([r['chunk_id'] for r in result['passages']], [row.pk])
        self.assertEqual(result['adaptive_selection']['compressed_count'], 0)
        self.assertLessEqual(result['adaptive_selection']['context_chars'], 10)

    def test_empty_and_invalid(self):
        result = retrieve_multi_query('bluebird database', 'a', adaptive=True)
        self.assertEqual(result['adaptive_selection']['selected_k'], 0)
        with self.assertRaises(RetrievalError):
            retrieve_multi_query('bluebird database', 'a', adaptive=True, top_k=9)
        self.embed.assert_not_called()
