"""Real PostgreSQL/queue/renderer integration, inference mocked at existing seam."""
import json
from datetime import timedelta
from hashlib import sha256
from unittest.mock import patch
from uuid import uuid4
from django.test import TransactionTestCase
from django.utils import timezone
from artifacts.jobs import GenerationJob
from artifacts.models import GeneratedArtifact
from artifacts.management.commands import generation_worker
from knowledge.grounding import ABSTENTION
from . import real_evidence_integration_test as legacy, synthesis
from .artifact_workflow_test import definition_five
from .execution import process_one
from .models import WorkflowRun, WorkflowArtifact


class SchemaFiveTests(TransactionTestCase):
    setUp = legacy.RealEvidenceTests.setUp
    mock = legacy.RealEvidenceTests.mock
    document = legacy.RealEvidenceTests.document
    reference = legacy.RealEvidenceTests.reference
    outcome = legacy.RealEvidenceTests.outcome
    make_run = legacy.RealEvidenceTests.make_run
    tick = legacy.RealEvidenceTests.tick
    approve = legacy.RealEvidenceTests.approve

    def version(self,engine='langchain'):
        version=legacy.RealEvidenceTests.version(self,engine)
        version.definition=definition_five(engine,fmt=getattr(self,'fmt','json'),names=getattr(self,'names',('calculator',)),evaluate=True)
        version.save(update_fields=['definition'])
        return version

    def url(self,run,suffix=''):
        return legacy.ROOT+'runs/'+str(run.pk)+'/'+suffix

    def submit_export(self,engine='langchain',fmt='json'):
        self.fmt=fmt
        run=self.make_run(engine)
        self.approve(run)
        self.assertEqual(run.approval_binding['schema'],'enterprise-approval-binding-v4')
        self.assertEqual(run.approval_binding['target']['artifact']['format'],fmt)
        self.tick(run); self.tick(run); self.tick(run) # tool, synthesis, evaluation
        self.assertEqual(run.status,'queued')
        self.assertFalse(WorkflowArtifact.objects.filter(run=run).exists())
        self.tick(run) # submit only
        self.assertEqual(run.status,'queued')
        self.assertEqual(run.cursor,len(run.definition['steps'])-1)
        row=WorkflowArtifact.objects.get(run=run)
        self.assertEqual(row.job.status,'queued')
        self.assertIsNone(row.payload)
        return run,row

    def complete(self,engine='langchain',fmt='json'):
        run,row=self.submit_export(engine,fmt)
        with patch.object(generation_worker,'create_artifact_endpoint') as fallback:
            self.assertTrue(generation_worker.process_one()); fallback.assert_not_called()
        self.tick(run)
        self.assertEqual(run.status,'completed')
        row.refresh_from_db()
        self.assertEqual(row.job.status,'completed')
        self.assertEqual(row.sha256,sha256(bytes(row.payload)).hexdigest())
        return run,row

    def test_nonblocking_submission_and_no_duplicate_job(self):
        run,row=self.submit_export()
        self.assertFalse(process_one())
        self.assertEqual(GenerationJob.objects.count(),1)
        self.assertEqual(self.client.get(self.url(run,'artifact/')).status_code,404)
        self.assertTrue(generation_worker.process_one())
        self.assertFalse(generation_worker.process_one())
        self.tick(run); self.assertEqual(run.status,'completed')
        self.assertFalse(process_one()); self.assertEqual(GenerationJob.objects.count(),1)
        self.generate.assert_called_once()
        self.assertEqual(GeneratedArtifact.objects.count(),0)

    def test_download_exact_and_cross_owner_denied(self):
        run,row=self.complete()
        details=self.client.get(self.url(run))
        self.assertEqual(details.status_code,200)
        self.assertEqual(details.data['artifact']['sha256'],row.sha256)
        response=self.client.get(self.url(run,'artifact/'))
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.content,bytes(row.payload))
        self.assertEqual(response['Cache-Control'],'private, no-store')
        self.assertTrue(response['Content-Disposition'].startswith('attachment;'))
        self.assertIn(legacy.TEXT_A,json.loads(response.content)['answer'])
        self.assertNotIn(legacy.TEXT_B,str(json.loads(response.content)))
        self.assertEqual(self.other.get(self.url(run,'artifact/')).status_code,404)

    def test_internal_job_not_public(self):
        run,row=self.submit_export()
        url='/api/artifacts/jobs/'+str(row.job_id)+'/'
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.delete(url).status_code,404)
        self.assertEqual(self.other.get(url).status_code,404)
        self.assertEqual(self.client.get('/api/artifacts/jobs/').data['jobs'],[])
        row.job.status='failed'; row.job.save(update_fields=['status'])
        self.assertEqual(self.client.delete('/api/artifacts/jobs/failed/').status_code,200)
        self.assertTrue(GenerationJob.objects.filter(pk=row.job_id).exists())
        self.tick(run); self.assertEqual(run.status,'failed')

    def test_revoke_before_render(self):
        run,row=self.submit_export(); self.doc_a.delete()
        with patch('enterprise_workflows.artifact_render.render') as renderer:
            self.assertTrue(generation_worker.process_one()); renderer.assert_not_called()
        self.assertTrue(process_one()); run.refresh_from_db(); row.refresh_from_db()
        self.assertIn(run.status,('failed','interrupted')); self.assertIsNone(row.payload)
        self.assertEqual(self.client.get(self.url(run,'artifact/')).status_code,404)

    def test_revoke_after_render_before_publication(self):
        run,row=self.submit_export(); self.assertTrue(generation_worker.process_one())
        self.doc_a.delete(); self.assertTrue(process_one())
        run.refresh_from_db(); row.refresh_from_db()
        self.assertIn(run.status,('failed','interrupted')); self.assertIsNone(row.payload)

    def test_revoke_after_completion(self):
        run,row=self.complete(); self.doc_a.delete()
        response=self.client.get(self.url(run))
        self.assertTrue(response.data['output_unavailable']); self.assertIsNone(response.data['artifact'])
        self.assertEqual(self.client.get(self.url(run,'artifact/')).status_code,404)

    def test_payload_hash_tamper(self):
        run,row=self.complete(); row.payload=b'{}'; row.save(update_fields=['payload'])
        self.assertEqual(self.client.get(self.url(run,'artifact/')).status_code,404)
        self.assertTrue(self.client.get(self.url(run)).data['output_unavailable'])

    def test_job_identity_tamper_no_provider_fallback(self):
        run,row=self.submit_export()
        GenerationJob.objects.filter(pk=row.job_id).update(provider='openai',parameters={})
        with patch.object(generation_worker,'create_artifact_endpoint') as fallback, patch('enterprise_workflows.artifact_render.render') as renderer:
            self.assertTrue(generation_worker.process_one()); fallback.assert_not_called(); renderer.assert_not_called()
        self.assertTrue(process_one()); run.refresh_from_db(); row.refresh_from_db()
        self.assertIn(run.status,('failed','interrupted')); self.assertIsNone(row.payload)

    def test_cancel_before_export_submission(self):
        run=self.make_run(); self.approve(run)
        self.assertEqual(self.client.post(self.url(run,'cancel/'),{},format='json').status_code,200)
        self.assertFalse(process_one()); self.assertFalse(WorkflowArtifact.objects.exists())
        self.assertFalse(GenerationJob.objects.exists())

    def test_cancel_queued_export(self):
        run,row=self.submit_export()
        self.assertEqual(self.client.post(self.url(run,'cancel/'),{},format='json').status_code,200)
        row.refresh_from_db(); run.refresh_from_db()
        self.assertEqual(run.status,'cancelled'); self.assertEqual(row.job.status,'cancelled')
        self.assertFalse(generation_worker.process_one()); self.assertIsNone(row.payload)

    def test_cancel_after_render_before_publication(self):
        run,row=self.submit_export(); self.assertTrue(generation_worker.process_one())
        self.assertEqual(self.client.post(self.url(run,'cancel/'),{},format='json').status_code,200)
        row.refresh_from_db(); self.assertIsNone(row.payload)
        self.assertEqual(self.client.get(self.url(run,'artifact/')).status_code,404)

    def test_uncertain_running_job_not_replayed(self):
        run,row=self.submit_export()
        GenerationJob.objects.filter(pk=row.job_id).update(status='running',started_at=timezone.now())
        with patch('enterprise_workflows.artifact_render.render') as renderer:
            self.assertFalse(generation_worker.process_one()); renderer.assert_not_called()
        self.tick(run); self.assertEqual(run.status,'failed')
        self.assertEqual(GenerationJob.objects.count(),1)

    def test_deadline_before_render(self):
        run,row=self.submit_export()
        WorkflowRun.objects.filter(pk=run.pk).update(created_at=timezone.now()-timedelta(minutes=31))
        self.assertFalse(process_one()); run.refresh_from_db(); row.refresh_from_db()
        self.assertEqual(run.status,'failed'); self.assertEqual(row.job.status,'cancelled')
        self.assertIsNone(row.payload)

    def test_abstention_skips_job(self):
        run=self.make_run()
        self.generate.side_effect=None
        self.generate.return_value=synthesis.SynthesisResult(engine='langchain',model='llama3.2',answer=ABSTENTION,grounding_status='insufficient_evidence',generation_performed=False)
        self.approve(run)
        for _ in range(4): self.tick(run)
        self.assertEqual(run.status,'completed'); self.assertFalse(GenerationJob.objects.exists())
        result=self.client.get(self.url(run)).data
        self.assertEqual(result['answer'],ABSTENTION); self.assertIsNone(result['artifact'])

    def test_owner_terminal_deletion_removes_only_linked_job(self):
        run,row=self.complete()
        other=GenerationJob.objects.create(owner_sub=legacy.OTHER,prompt='Synthetic unrelated job',provider='ollama',output_format='text',status='completed')
        self.assertEqual(self.other.delete(self.url(run)).status_code,404)
        self.assertEqual(self.client.delete(self.url(run)).status_code,204)
        self.assertFalse(WorkflowArtifact.objects.filter(pk=row.pk).exists())
        self.assertFalse(GenerationJob.objects.filter(pk=row.job_id).exists())
        self.assertTrue(GenerationJob.objects.filter(pk=other.pk).exists())

    def test_api_definition_publish_and_idempotent_run(self):
        spec=definition_five(fmt='word')
        response=self.client.post(legacy.ROOT+'definitions/',{'name':'Synthetic export','definition':spec},format='json')
        self.assertEqual(response.status_code,201)
        wf=response.data['id']
        self.assertEqual(self.client.post(legacy.ROOT+'definitions/'+wf+'/versions/1/publish/',{},format='json').status_code,200)
        body={'workflow_id':wf,'version':1,'request_id':str(uuid4()),'inputs':{'question':legacy.QUESTION,'document_ids':[self.doc_a.pk]}}
        one=self.client.post(legacy.ROOT+'runs/',body,format='json')
        two=self.client.post(legacy.ROOT+'runs/',body,format='json')
        self.assertEqual(one.status_code,202); self.assertEqual(two.status_code,200)
        self.assertEqual(one.data['id'],two.data['id']); self.assertEqual(WorkflowRun.objects.count(),1)

    def test_all_frameworks_with_real_export_renderers(self):
        for engine,fmt in [('custom','text'),('langchain','word'),('llamaindex','excel'),('langgraph','pdf')]:
            with self.subTest(engine=engine,fmt=fmt):
                run,row=self.complete(engine,fmt)
                self.assertEqual(row.format,fmt)
                self.assertEqual(self.client.get(self.url(run,'artifact/')).status_code,200)

    def test_grounded_export_without_irrelevant_tool(self):
        self.names=()
        run=self.make_run(); self.approve(run)
        self.assertEqual(run.approval_binding['target']['workflow']['tools'],[])
        self.tick(run); self.tick(run); self.tick(run)
        self.assertTrue(generation_worker.process_one()); self.tick(run)
        self.assertEqual(run.status,'completed'); self.assertEqual(run.tool_results,[])
        self.assertEqual(self.client.get(self.url(run,'artifact/')).status_code,200)
