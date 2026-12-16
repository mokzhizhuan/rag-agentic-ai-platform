from unittest.mock import patch
from django.test import TestCase
from .models import KnowledgeDocument, KnowledgeChunk
from .grounding import ABSTENTION, prepare_grounded_retrieval, validate_grounded_answer
from .retrieval import RetrievalError


class GroundingIntegrationTests(TestCase):
    def setUp(self):
        for owner in ('a', 'b'):
            doc = KnowledgeDocument.objects.create(owner_sub=owner, filename='test.xlsx', byte_size=10,
                status='ready', embedding_provider='ollama', embedding_model='test')
            KnowledgeChunk.objects.create(document=doc, index=0, text=f'Bluebird uses {owner}.',
                embedding=[1.,0.,0.], chunk_metadata={'source': {'worksheet': 'Infrastructure', 'row': 2}})
            if owner == 'a': self.allowed = doc.pk
        for target, value in [('knowledge.hybrid.config', ('ollama','test')), ('knowledge.hybrid.embed', [[1.,0.,0.]])]:
            p = patch(target, return_value=value); p.start(); self.addCleanup(p.stop)

    def test_authorized_registry(self):
        result = prepare_grounded_retrieval('Bluebird', 'a', adaptive=True,
            metadata_filters={'worksheet':'Infrastructure'}, document_ids=[self.allowed])
        self.assertEqual(len(result['citation_registry']), 1)
        self.assertNotIn('Bluebird uses b.', result['grounded_prompt'])
        self.assertEqual(validate_grounded_answer('Bluebird uses a. [1]', result['citation_registry'])['status'], 'literal_match')
        with self.assertRaises(RetrievalError):
            prepare_grounded_retrieval('Bluebird', 'b', document_ids=[self.allowed])

    def test_empty_and_compression(self):
        for options in ({'max_chars': 1}, {'metadata_filters': {'worksheet':'missing'}}):
            result = prepare_grounded_retrieval('Bluebird', 'a', **options)
            self.assertFalse(result['generation_required'])
            self.assertEqual(result['abstention'], ABSTENTION)
            self.assertEqual(result['citation_registry'], [])
