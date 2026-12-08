from unittest.mock import patch
from django.test import TestCase
from .models import KnowledgeDocument, KnowledgeChunk
from .compression import retrieve_compressed
from .retrieval import RetrievalError


class CompressionIntegrationTests(TestCase):
    def test_scope(self):
        for owner in ('a', 'b'):
            doc = KnowledgeDocument.objects.create(owner_sub=owner, filename='test.txt', byte_size=10,
                status='ready', embedding_provider='ollama', embedding_model='test')
            KnowledgeChunk.objects.create(document=doc, index=0, text='Bluebird '+owner, embedding=[1.,0.,0.])
            if owner == 'a':
                allowed = doc.pk
        with patch('knowledge.hybrid.config', return_value=('ollama','test')), patch('knowledge.hybrid.embed', return_value=[[1.,0.,0.]]):
            result = retrieve_compressed('Bluebird', 'a', document_ids=[allowed])
            self.assertEqual(result['compression']['context'], 'Bluebird a')
            with self.assertRaises(RetrievalError):
                retrieve_compressed('Bluebird', 'b', document_ids=[allowed])

    def test_invalid_budget_before_retrieval(self):
        with patch('knowledge.multi_query.retrieve_multi_query') as retrieve:
            with self.assertRaises(RetrievalError):
                retrieve_compressed('Bluebird', 'a', max_chars=0)
            retrieve.assert_not_called()
