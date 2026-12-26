from unittest.mock import patch
from django.test import TestCase
from rest_framework.test import APIClient
from .models import KnowledgeDocument, KnowledgeChunk
from core.test_people import ENGINEER, people, signed_in

URL = '/api/knowledge/retrieval-comparison/'


@people()
class ComparisonIntegrationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=signed_in('a', ENGINEER))
        self.a = self.chunk('a','a.xlsx','Bluebird uses Keycloak.', 'Inventory')
        self.extra = self.chunk('a','extra.xlsx','Bluebird uses Docker.', 'Other')
        self.b = self.chunk('b','b.xlsx','Bluebird uses PRIVATE-B.', 'Inventory')
        self.bad = self.chunk('a','bad.xlsx','Bluebird uses old model.', 'Inventory', model='old')
        for target in ('knowledge.embeddings.config', 'knowledge.hybrid.config'):
            p=patch(target, return_value=('ollama','test')); p.start(); self.addCleanup(p.stop)
        for target in ('knowledge.embeddings.embed', 'knowledge.hybrid.embed'):
            p=patch(target, return_value=[[1.,0.,0.]]); mock=p.start(); self.addCleanup(p.stop)
            if target=='knowledge.hybrid.embed': self.hybrid_embed=mock
            else: self.standard_embed=mock

    def chunk(self, owner, filename, text, sheet, model='test'):
        doc = KnowledgeDocument.objects.create(owner_sub=owner,filename=filename,byte_size=10,
                    status='ready',embedding_provider='ollama',embedding_model=model)
        return KnowledgeChunk.objects.create(document=doc,index=0,text=text,embedding=[1.,0.,0.],
                    chunk_metadata={'source':{'worksheet':sheet,'row':2},'parent_text':'omitted'})

    def post(self, **options):
        return self.client.post(URL, {'question':'Bluebird?',**options}, format='json')

    def test_profiles_and_scope(self):
        response = self.post(metadata_filters={'worksheet':'Inventory'}, answer='Bluebird uses Keycloak. [1]')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response['Cache-Control'],'no-store')
        self.assertFalse(response.data['generation_performed'])
        self.assertEqual([r['profile'] for r in response.data['results']], ['standard','advanced','deep'])
        for result in response.data['results']:
            self.assertEqual([r['chunk_id'] for r in result['evidence']], [self.a.pk])
            self.assertGreaterEqual(result['retrieval_ms'],0)
            self.assertEqual(result['retained_count'],1)
            self.assertNotIn('parent_text',str(result))
        self.assertIsNone(response.data['results'][0]['grounding'])
        self.assertEqual(response.data['results'][1]['grounding']['status'],'literal_match')
        self.assertEqual(response.data['results'][2]['grounding']['status'],'literal_match')

    def test_authorization_and_invalid_before_embedding(self):
        for options in ({'document_ids':[self.b.document_id]}, {'document_ids':[self.bad.document_id]},
                        {'owner_sub':'b'}, {'profiles':['unknown']}, {'metadata_filters':{'bad':1}}):
            self.assertEqual(self.post(**options).status_code,400)
        self.hybrid_embed.assert_not_called(); self.standard_embed.assert_not_called()

    def test_unauthenticated(self):
        self.client.force_authenticate(user=None)
        self.assertIn(self.post().status_code,(401,403))
        self.hybrid_embed.assert_not_called(); self.standard_embed.assert_not_called()

    def test_empty_filters_and_no_widening(self):
        response = self.post(metadata_filters={'worksheet':'Missing'})
        self.assertEqual(response.status_code,200,response.data)
        for result in response.data['results']:
            self.assertEqual(result['evidence'],[])
            self.assertEqual(result['context_chars'],0)
        self.hybrid_embed.assert_not_called(); self.standard_embed.assert_not_called()

    def test_order_and_query_plan(self):
        response = self.post(question='Which database? Which authentication?', profiles=['deep','advanced'],
                             document_ids=[self.a.document_id], adaptive=False)
        self.assertEqual(response.status_code,200,response.data)
        deep, advanced = response.data['results']
        self.assertEqual([deep['profile'],advanced['profile']], ['deep','advanced'])
        self.assertGreater(len(deep['planned_queries']),1)
        self.assertEqual(len(advanced['planned_queries']),1)
        self.assertIsNone(deep['adaptive_selection'])
        self.assertEqual(self.standard_embed.call_count,0)
        self.assertEqual(self.hybrid_embed.call_count,len(deep['planned_queries'])+1)

    def test_no_paid_provider(self):
        with patch('knowledge.embeddings.config',return_value=('openai','test')):
            self.assertEqual(self.post().status_code,400)
        self.hybrid_embed.assert_not_called(); self.standard_embed.assert_not_called()

    def test_compression_budget(self):
        response = self.post(max_chars=1, document_ids=[self.a.document_id])
        self.assertEqual(response.status_code,200,response.data)
        baseline, *advanced = response.data['results']
        self.assertGreater(baseline['context_chars'],1)
        for result in advanced:
            self.assertEqual(result['retained_count'],0)
            self.assertFalse(result['generation_required'])
            self.assertIsNotNone(result['abstention'])

    def test_provider_failure_is_not_partial_success(self):
        self.hybrid_embed.side_effect=RuntimeError('private provider error')
        response=self.post()
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private',str(response.data))
