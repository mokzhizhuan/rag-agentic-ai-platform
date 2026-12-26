"""Synthetic PostgreSQL tests. Never run against the application database."""
from unittest.mock import patch
from uuid import uuid4
from django.db import connection, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient
from knowledge.grounding import ABSTENTION
from .models import Workflow, WorkflowVersion, WorkflowRun
from .execution import claim, step, pause, decide, cancel
from .validation import TEMPLATES
from core.test_people import people, signed_in

ROOT = '/api/workflows/'


@people("workflow-owner-a", "workflow-owner-b")
class WorkflowTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, 'postgresql')
        self.assertEqual(connection.settings_dict['NAME'], 'test_ragdb')
        self.client = APIClient()
        self.client.force_authenticate(user=signed_in('workflow-owner-a'))
        self.other = APIClient()
        self.other.force_authenticate(user=signed_in('workflow-owner-b'))
        env = patch.dict('os.environ', {'RAG_TASK_EXECUTION_MODE':'celery','RAG_PHASE13_QUOTAS':'0','EMBEDDING_PROVIDER':'ollama'})
        env.start(); self.addCleanup(env.stop)

    def make(self, template='knowledge-research'):
        spec = {'schema':1,'steps':TEMPLATES[template]}
        w = Workflow.objects.create(owner_sub='workflow-owner-a',name='Synthetic')
        v = WorkflowVersion.objects.create(workflow=w,number=1,definition=spec,published=True)
        return w,v

    def run_record(self, template='knowledge-research'):
        w,v = self.make(template)
        return WorkflowRun.objects.create(owner_sub=w.owner_sub,version=v,request_id=uuid4(),definition=v.definition,inputs={'question':'Synthetic test question','document_ids':None})

    def test_unauthenticated(self):
        self.assertIn(APIClient().get(ROOT+'definitions/').status_code,(401,403))

    def test_version_and_owner_isolation(self):
        spec = {'schema':1,'steps':['retrieve','synthesize']}
        r = self.client.post(ROOT+'definitions/',{'name':'Fixture','definition':spec},format='json')
        self.assertEqual(r.status_code,201,r.data)
        wid = r.data['id']; path = ROOT+'definitions/'+wid+'/versions/'
        self.assertEqual(self.other.get(path).status_code,404)
        self.assertEqual(self.other.post(path+'1/publish/',{},format='json').status_code,404)
        self.assertEqual(self.client.post(path+'1/publish/',{},format='json').status_code,200)
        self.assertEqual(self.client.post(path,{'schema':1,'steps':['retrieve','approve','synthesize']},format='json').status_code,201)
        self.assertEqual(WorkflowVersion.objects.get(workflow_id=wid,number=1).definition,spec)

    def test_run_idempotency_and_cross_owner(self):
        w,v=self.make()
        body={'workflow_id':str(w.pk),'version':1,'request_id':str(uuid4()),'inputs':{'question':'Synthetic fixture'}}
        r=self.client.post(ROOT+'runs/',body,format='json'); self.assertEqual(r.status_code,202,r.data)
        self.assertEqual(self.client.post(ROOT+'runs/',body,format='json').data['id'],r.data['id'])
        self.assertEqual(self.other.post(ROOT+'runs/',body,format='json').status_code,404)
        self.assertEqual(self.other.get(ROOT+'runs/'+r.data['id']+'/').status_code,404)
        self.assertEqual(self.other.post(ROOT+'runs/'+r.data['id']+'/cancel/',{},format='json').status_code,404)
        body['inputs']['question']='Different question'
        self.assertEqual(self.client.post(ROOT+'runs/',body,format='json').status_code,409)

    def test_no_evidence_completes_without_generation(self):
        run=self.run_record('document-analysis')
        with patch('enterprise_workflows.adapters.retrieve',return_value=[]), patch('enterprise_workflows.adapters.registry',return_value=[]), patch('chat.providers.stream_generate') as generate:
            for _ in range(3): self.assertEqual(claim(),run.pk); step(run.pk)
        generate.assert_not_called(); run.refresh_from_db()
        self.assertEqual(run.status,'completed'); self.assertEqual(run.answer,ABSTENTION)
        self.assertEqual(run.evaluation['status'],'abstained')

    def test_approval_and_replay(self):
        run=self.run_record('approved-investigation'); run.cursor=1; run.status='running'; run.save()
        with transaction.atomic(): pause(run)
        ident=run.approval['id']; path=ROOT+'runs/'+str(run.pk)+'/approvals/'+ident+'/'
        self.assertEqual(self.other.post(path,{'decision':'approve'},format='json').status_code,404)
        with patch('enterprise_workflows.adapters.registry',return_value=[]):
            self.assertEqual(self.client.post(path,{'decision':'approve'},format='json').status_code,200)
            self.assertEqual(self.client.post(path,{'decision':'approve'},format='json').status_code,409)
        run.refresh_from_db(); self.assertEqual(run.cursor,2)

    def test_changed_approval_denied(self):
        run=self.run_record('approved-investigation');run.cursor=1;run.status='running';run.save();pause(run)
        ident=run.approval['id'];run.inputs['question']='Tampered';run.save()
        with transaction.atomic(): self.assertFalse(decide(run,ident,'approve'))
        run.refresh_from_db();self.assertEqual(run.error_code,'approval_invalid')

    def test_uncertain_step_not_replayed(self):
        run=self.run_record();self.assertEqual(claim(),run.pk);self.assertIsNone(claim());run.refresh_from_db()
        self.assertEqual(run.status,'interrupted');self.assertEqual(run.error_code,'uncertain_execution')

    def test_cancel_queued(self):
        run=self.run_record()
        with transaction.atomic(): cancel(run)
        self.assertIsNone(claim());run.refresh_from_db();self.assertEqual(run.status,'cancelled')

    def test_output_withheld_if_evidence_changes(self):
        run=self.run_record();run.status='completed';run.answer='Private result';run.save()
        with patch('enterprise_workflows.views.registry',side_effect=ValueError('changed')):
            r=self.client.get(ROOT+'runs/'+str(run.pk)+'/')
        self.assertEqual(r.status_code,200);self.assertTrue(r.data['output_unavailable']);self.assertEqual(r.data['answer'],'')

    def test_scope_revalidated_against_real_database(self):
        from knowledge.models import KnowledgeDocument, KnowledgeChunk
        from knowledge.embeddings import config
        from .adapters import reference, registry
        provider,model=config()
        doc=KnowledgeDocument.objects.create(owner_sub='workflow-owner-a',filename='synthetic.txt',file='synthetic.txt',byte_size=20,status='ready',embedding_provider=provider,embedding_model=model)
        chunk=KnowledgeChunk.objects.create(document=doc,index=0,text='Synthetic test question has an answer.',embedding=[1.0,0.0])
        refs=[reference(dict(document_id=doc.pk,chunk_index=0,filename=doc.filename,page=None,text=chunk.text))]
        self.assertEqual(registry(doc.owner_sub,refs,[doc.pk],'Synthetic test question')[0]['excerpts'],[chunk.text])
        with self.assertRaises(Exception): registry('workflow-owner-b',refs,[doc.pk],'Synthetic test question')
        chunk.text='Different source.';chunk.save(update_fields=['text'])
        with self.assertRaises(Exception): registry(doc.owner_sub,refs,[doc.pk],'Synthetic test question')

    def test_draft_run_denied(self):
        w,v=self.make();v.published=False;v.save(update_fields=['published'])
        r=self.client.post(ROOT+'runs/',{'workflow_id':str(w.pk),'version':1,'request_id':str(uuid4()),'inputs':{'question':'Synthetic test'}},format='json')
        self.assertEqual(r.status_code,404)

    def test_queued_cancel_wins(self):
        run=self.run_record();self.assertEqual(claim(),run.pk)
        with transaction.atomic():
            run.refresh_from_db();cancel(run)
        with patch('enterprise_workflows.adapters.retrieve',return_value=[]): step(run.pk)
        run.refresh_from_db();self.assertEqual(run.status,'cancelled');self.assertEqual(run.evidence,[])
