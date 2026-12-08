from unittest.mock import patch
from django.test import TestCase
from .models import KnowledgeDocument, KnowledgeChunk
from .hybrid import retrieve_candidates
from .compression import retrieve_compressed
from .retrieval import RetrievalError


class MetadataIntegrationTests(TestCase):
    def setUp(self):
        p = patch('knowledge.hybrid.config', return_value=('ollama','test'))
        p.start(); self.addCleanup(p.stop)
        p = patch('knowledge.hybrid.embed', return_value=[[1.,0.,0.]])
        self.embed = p.start(); self.addCleanup(p.stop)

    def chunk(self, owner='a', filename='test.xlsx', source=None, page=None, **kwargs):
        doc = KnowledgeDocument.objects.create(owner_sub=owner, filename=filename,
            byte_size=10, status='ready', embedding_provider='ollama', embedding_model='test', **kwargs)
        return KnowledgeChunk.objects.create(document=doc, index=0, page=page,
            text='bluebird database', embedding=[1.,0.,0.],
            chunk_metadata={'source':source} if source is not None else {})

    def test_before_ranking(self):
        self.chunk(filename='other.pdf')
        row = self.chunk(source={'worksheet':'Infra','row':2})
        self.chunk(source={'worksheet':'Infra','row':3})
        self.chunk(owner='b', source={'worksheet':'Infra','row':2})
        filters = {'format':'xlsx','worksheet':'Infra','row_min':2,'row_max':2}
        result = retrieve_candidates('bluebird','a',candidate_limit=1,metadata_filters=filters)
        self.assertEqual(result['semantic'], [row.pk])
        self.assertEqual(result['keyword'], [row.pk])
        self.assertEqual(result['candidates'][0]['chunk_metadata'], row.chunk_metadata)

    def test_legacy_and_page(self):
        row = self.chunk(filename='LEGACY.PDF',page=3)
        self.chunk(filename='other.pdf',page=2)
        result = retrieve_candidates('bluebird','a',metadata_filters={'format':'pdf','page_min':3})
        self.assertEqual(result['semantic'], [row.pk])

    def test_empty_no_widening(self):
        self.chunk()
        self.chunk(source={'row':'3'})
        result = retrieve_candidates('bluebird','a',metadata_filters={'row_min':1})
        self.assertEqual(result['candidates'], [])
        self.embed.assert_not_called()

    def test_scope_and_invalid(self):
        row = self.chunk(owner='b')
        for opts in ({'document_ids':[row.document_id],'metadata_filters':{'format':'pdf'}}, {'metadata_filters':{'owner_sub':'b'}}):
            with self.assertRaises(RetrievalError):
                retrieve_candidates('bluebird','a',**opts)
        self.embed.assert_not_called()

    def test_compressed_multi_query(self):
        row = self.chunk(source={'worksheet':'Infra','row':2},chunking_strategy='hierarchical')
        self.chunk(source={'worksheet':'Other','row':2})
        result = retrieve_compressed('What is bluebird? And which database?', 'a',
            metadata_filters={'worksheet':'Infra','chunking_strategy':'hierarchical'})
        self.assertEqual([r['chunk_id'] for r in result['passages']], [row.pk])
        self.assertEqual(result['compression']['passages'][0]['chunk_metadata'], row.chunk_metadata)
        self.assertEqual(self.embed.call_count, 3)
