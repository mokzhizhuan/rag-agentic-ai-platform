"""Explicit opt-in local inference tests. Never registered in hosted or offline CI.
Run only through the guarded local runner against a disposable Django test database.
"""
import os
import math
from tempfile import TemporaryDirectory
from uuid import uuid4
from django.db import connection
from django.test import TransactionTestCase
from knowledge.models import KnowledgeDocument
from knowledge.ingest import ingest_document
from knowledge.embeddings import config
from ai_frameworks.unified.contracts import ExecutionRequest
from ai_frameworks.unified.service import execute
from ai_frameworks.evaluation.quality_capture import configuration


class LocalInferenceBase(TransactionTestCase):
    def setUp(self):
        self.assertEqual(os.environ.get('PHASE1611_LIVE_OPT_IN'),'1')
        self.assertEqual(connection.vendor,'postgresql')
        self.assertEqual(connection.settings_dict['NAME'],'test_ragdb')
        for key in ('RAG_LANGSMITH_ENABLED','RAG_LANGFUSE_ENABLED','LANGSMITH_TRACING','LANGCHAIN_TRACING_V2'):
            self.assertIn(os.environ.get(key,'').lower(),('','0','false'))
        self.assertEqual(os.environ.get('OLLAMA_BASE_URL'),'http://host.docker.internal:11434')
        self.assertEqual(config()[0],'ollama')
        self.media=TemporaryDirectory(); self.addCleanup(self.media.cleanup)
        settings=self.settings(MEDIA_ROOT=self.media.name); settings.enable(); self.addCleanup(settings.disable)
        marker=uuid4().hex
        self.a='phase1611-a-'+marker; self.b='phase1611-b-'+marker
        self.doc_a=self.ingest(self.a,'Project Cedar uses PostgreSQL as its database.')
        self.doc_b=self.ingest(self.b,'Project Cedar uses MongoDB as its database.')
        self.question='Which database does Project Cedar use?'

    def ingest(self,owner,text):
        data=text.encode('utf-8')
        doc=KnowledgeDocument.objects.create(owner_sub=owner,filename='cedar.txt',byte_size=len(data),chunking_strategy='standard')
        ingest_document(doc,data); doc.refresh_from_db()
        self.assertEqual(doc.status,'ready'); self.assertGreater(doc.chunk_count,0)
        self.assertEqual(doc.embedding_provider,'ollama')
        for chunk in doc.chunks.all():
            self.assertEqual(len(chunk.embedding),768)
            self.assertTrue(all(math.isfinite(float(x)) for x in chunk.embedding))
        return doc

    def verify_engine(self,engine):
        configuration([engine],False)
        for owner,doc,expected,forbidden in ((self.a,self.doc_a,'postgresql','mongodb'),(self.b,self.doc_b,'mongodb','postgresql')):
            result=execute(ExecutionRequest(owner_sub=owner,question=self.question,engine=engine,document_ids=(doc.pk,)))
            print('LIVE_ENGINE',engine,'status='+result.status,'grounding='+str(result.grounding_status),'generated='+str(result.generation_performed),'ms='+str(result.duration_ms),'error='+str(result.error_code),flush=True)
            self.assertEqual(result.status,'completed',result.error_code)
            self.assertTrue(result.generation_performed)
            self.assertIn(result.grounding_status,('literal_match','extractive_fallback'))
            self.assertIn(expected,result.answer.lower()); self.assertNotIn(forbidden,result.answer.lower())
            self.assertTrue(result.evidence); self.assertTrue(all(ref.document_id==doc.pk for ref in result.evidence))
        denied=execute(ExecutionRequest(owner_sub=self.a,question=self.question,engine=engine,document_ids=(self.doc_b.pk,)))
        self.assertEqual((denied.status,denied.error_code),('failed','scope_unavailable'))
        self.assertFalse(denied.generation_performed); self.assertFalse(denied.evidence)


class NativeInferenceTests(LocalInferenceBase):
    def test_custom(self): self.verify_engine('custom')
    def test_langchain(self): self.verify_engine('langchain')
    def test_langgraph(self): self.verify_engine('langgraph')
    def test_llamaindex(self): self.verify_engine('llamaindex')


class LangflowInferenceTests(LocalInferenceBase):
    def test_langflow(self):
        self.assertEqual(os.environ.get('PHASE1611_LANGFLOW_LOCAL_CONFIRMED'),'1')
        self.verify_engine('langflow')
