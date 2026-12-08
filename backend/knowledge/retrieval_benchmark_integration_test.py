from unittest.mock import patch
from django.test import TestCase
from .models import KnowledgeDocument, KnowledgeChunk
from .hybrid import retrieve_candidates
from .retrieval_benchmark import run_benchmark


class RetrievalBenchmarkIntegrationTests(TestCase):
    def setUp(self):
        self.a=self.chunk('a','atlas.txt','Project Atlas uses Keycloak. The authentication service is Keycloak.')
        self.b=self.chunk('b','private.txt','Project Atlas uses Keycloak.')
        self.c=self.chunk('a','other.txt','Unrelated content.')
        for target in ('knowledge.embeddings.config','knowledge.hybrid.config'):
            p=patch(target,return_value=('ollama','test')); p.start(); self.addCleanup(p.stop)
        for target in ('knowledge.embeddings.embed','knowledge.hybrid.embed'):
            p=patch(target,return_value=[[1.,0.,0.]]); m=p.start(); self.addCleanup(p.stop)
            if target=='knowledge.hybrid.embed': self.embed=m

    def chunk(self,owner,name,text):
        d=KnowledgeDocument.objects.create(owner_sub=owner,filename=name,byte_size=10,status='ready',embedding_provider='ollama',embedding_model='test')
        return KnowledgeChunk.objects.create(document=d,index=0,text=text,embedding=[1.,0.,0.])

    def dataset(self):
        return {'document_ids':[self.a.document_id], 'settings':{}, 'cases':[{'id':'atlas','question':'Which authentication service does Project Atlas use?', 'relevant_chunk_ids':[self.a.pk]}]}

    def test_keyword_fallback(self):
        r=retrieve_candidates('Which authentication service does Project Atlas use?','a',metadata_filters={'filename':'atlas.txt'})
        self.assertEqual(r['keyword'],[self.a.pk])
        self.assertEqual(r['semantic'],[self.a.pk])
        self.assertEqual(retrieve_candidates('Which authentication service does Project Atlas use?','a')['keyword'],[self.a.pk])
        self.assertEqual(retrieve_candidates('Project Atlas','a')['keyword'],[self.a.pk])
        self.assertEqual(retrieve_candidates('Which authentication service does Project Atlas use?','a',document_ids=[self.c.document_id])['keyword'],[])

    def test_benchmark(self):
        result=run_benchmark(self.dataset(),'a',3)
        self.assertEqual(len(result['observations']),9)
        self.assertEqual(result['summaries']['standard']['recall_at_k'],1.)
        self.assertEqual(result['summaries']['advanced']['keyword_hit_rate'],1.)
        self.assertEqual([x['execution_order'][0] for x in result['observations'][::3]],['standard','advanced','deep'])
        self.assertFalse('text' in result['observations'][0])

    def test_invalid_labels(self):
        d=self.dataset(); d['cases'][0]['relevant_chunk_ids']=[self.b.pk]
        with self.assertRaises(ValueError): run_benchmark(d,'a',1)
        self.embed.assert_not_called()

    def test_invalid_scope(self):
        d=self.dataset(); d['document_ids']=[self.b.document_id]
        with self.assertRaises(ValueError): run_benchmark(d,'a',1)
        self.embed.assert_not_called()

    def test_local_provider_only(self):
        with patch('knowledge.embeddings.config',return_value=('openai','test')):
            with self.assertRaises(ValueError): run_benchmark(self.dataset(),'a',1)
        self.embed.assert_not_called()

    def test_empty_labels(self):
        d=self.dataset(); d['cases'][0]['relevant_chunk_ids']=[]
        result=run_benchmark(d,'a',1)
        self.assertIsNone(result['summaries']['advanced']['recall_at_k'])
        self.assertEqual(result['summaries']['advanced']['empty_correct'],0.)

    def test_sufficiency_separate_from_empty_retrieval(self):
        d=self.dataset()
        d['cases'].append({'id':'missing','question':"What is Project Atlas's cloud hosting region?",'relevant_chunk_ids':[]})
        result=run_benchmark(d,'a',1)
        for profile in ('advanced','deep'):
            summary=result['summaries'][profile]
            self.assertEqual(summary['sufficiency_correct'],1.)
            self.assertEqual(summary['sufficiency_correct_n'],2)
            self.assertEqual(summary['empty_correct'],0.)
        self.assertIsNone(result['summaries']['standard']['sufficiency_correct'])
