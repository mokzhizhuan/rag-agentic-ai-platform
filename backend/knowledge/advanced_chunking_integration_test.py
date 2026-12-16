from unittest.mock import patch
from django.test import TestCase
from .models import KnowledgeDocument
from .ingest import ingest_document


class AdvancedChunkingIntegrationTests(TestCase):
    def make_doc(self, strategy='standard', engine='custom'):
        return KnowledgeDocument.objects.create(owner_sub='owner-a', filename='test.txt', byte_size=100,
            chunking_strategy=strategy, ingestion_engine=engine)

    @patch('knowledge.ingest.config', return_value=('ollama','test-model'))
    @patch('knowledge.ingest.embed', side_effect=lambda xs: [[1.,0.] for _ in xs])
    def test_persist_strategies(self, embed, config):
        for strategy in ('standard','semantic','hierarchical'):
            doc = self.make_doc(strategy)
            ingest_document(doc, b'Keycloak authenticates users. PostgreSQL stores data.')
            doc.refresh_from_db()
            self.assertEqual(doc.status, 'ready')
            self.assertEqual(doc.chunk_count, doc.chunks.count())
            chunk = doc.chunks.first()
            if strategy == 'standard':
                self.assertEqual(chunk.chunk_metadata, {})
            else:
                self.assertEqual(chunk.chunk_metadata['strategy'], strategy)
                self.assertEqual(chunk.chunk_metadata['start'], 0)
                if strategy == 'hierarchical':
                    self.assertIn(chunk.text, chunk.chunk_metadata['parent_text'])

    @patch('knowledge.ingest.embed')
    def test_invalid_engine(self, embed):
        doc = self.make_doc('semantic','langchain')
        with self.assertRaises(ValueError):
            ingest_document(doc, b'Hello.')
        embed.assert_not_called()
        self.assertFalse(doc.chunks.exists())

    @patch('knowledge.ingest.config', return_value=('ollama','test-model'))
    @patch('knowledge.ingest.embed', side_effect=[[[1.,0.]] * 12, RuntimeError('provider failure')])
    def test_atomic_failure(self, embed, config):
        doc = self.make_doc('hierarchical')
        with self.assertRaises(RuntimeError):
            ingest_document(doc, (('A' * 300 + '. ') * 15).encode())
        self.assertFalse(doc.chunks.exists())
