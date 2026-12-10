from . import real_evidence_integration_test as legacy
from .governed_tools_test import definition_four
from .execution import process_one
from .models import WorkflowRun
from unittest.mock import patch
from django.test import TransactionTestCase
from uuid import uuid4

class SchemaFourTests(TransactionTestCase):
    setUp = legacy.RealEvidenceTests.setUp
    mock = legacy.RealEvidenceTests.mock
    document = legacy.RealEvidenceTests.document
    reference = legacy.RealEvidenceTests.reference
    outcome = legacy.RealEvidenceTests.outcome
    make_run = legacy.RealEvidenceTests.make_run
    tick = legacy.RealEvidenceTests.tick
    approve = legacy.RealEvidenceTests.approve
    def version(self, engine='langchain'):
        version=legacy.RealEvidenceTests.version(self, engine)
        version.definition=definition_four(engine,evaluate=False)
        version.save(update_fields=['definition'])
        return version

    def test_schema_four_calculator_workflow(self):
        run=self.make_run()
        self.approve(run)
        self.assertEqual(run.approval_binding['schema'],'enterprise-approval-binding-v3')
        self.tick(run)
        self.assertEqual(run.tool_results[0]['output'],'3000')
        self.tick(run)
        self.assertEqual(run.status,'completed')
        result=self.client.get('/api/workflows/runs/'+str(run.pk)+'/')
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.data['tool_results'][0]['output'],'3000')
        self.assertFalse(result.data.get('output_unavailable'))

    def test_schema_four_result_tamper(self):
        run=self.make_run(); self.approve(run); self.tick(run)
        run.tool_results[0]['output']='999'
        run.save(update_fields=['tool_results'])
        self.assertTrue(process_one()); run.refresh_from_db()
        self.assertEqual(run.status,'interrupted')
        self.assertEqual(run.tool_results,[])

    def test_all_tools_real_scope(self):
        run=self.make_run()
        spec=definition_four(names=('calculator','knowledge_search','document_metadata'),evaluate=False)
        run.definition=spec; run.version.definition=spec
        run.version.save(update_fields=['definition']); run.save(update_fields=['definition'])
        self.approve(run)
        for _ in range(4): self.tick(run)
        self.assertEqual(run.status,'completed')
        self.assertEqual([r['tool'] for r in run.tool_results],['calculator','knowledge_search','document_metadata'])
        self.assertEqual(run.tool_results[1]['output'],[self.reference(self.chunk_a)])
        self.assertEqual([r['id'] for r in run.tool_results[2]['output']],[self.doc_a.pk])

    def test_cross_owner_scope_rejected(self):
        version=self.version()
        response=self.client.post('/api/workflows/runs/',{'workflow_id':str(version.workflow_id),'version':version.number,'request_id':str(uuid4()),'inputs':{'question':legacy.QUESTION,'document_ids':[self.doc_b.pk]}},format='json')
        self.assertEqual(response.status_code,400)
        self.assertFalse(WorkflowRun.objects.exists())

    def test_revoked_scope_before_tool(self):
        run=self.make_run(); self.approve(run)
        self.doc_a.delete()
        with patch('enterprise_workflows.governed_tools.execute') as dispatch:
            self.assertTrue(process_one()); dispatch.assert_not_called()
        run.refresh_from_db(); self.assertEqual(run.status,'interrupted'); self.assertEqual(run.tool_results,[])

    def test_uncertain_tool_not_replayed(self):
        run=self.make_run(); self.approve(run)
        run.status='running'; run.save(update_fields=['status'])
        with patch('enterprise_workflows.governed_tools.execute') as dispatch:
            process_one(); dispatch.assert_not_called()
        run.refresh_from_db(); self.assertEqual(run.status,'interrupted')
        self.assertEqual(run.error_code,'uncertain_execution')

    def test_completed_tool_output_withheld_after_revocation(self):
        run=self.make_run(); self.approve(run); self.tick(run); self.tick(run)
        self.doc_a.delete()
        response=self.client.get('/api/workflows/runs/'+str(run.pk)+'/')
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.data['output_unavailable'])
        self.assertEqual(response.data['tool_results'],[])

    def test_cancel_before_tool(self):
        run=self.make_run(); self.approve(run)
        response=self.client.post('/api/workflows/runs/'+str(run.pk)+'/cancel/',{},format='json')
        self.assertEqual(response.status_code,200)
        with patch('enterprise_workflows.governed_tools.execute') as dispatch:
            self.assertFalse(process_one()); dispatch.assert_not_called()
        run.refresh_from_db(); self.assertEqual(run.status,'cancelled'); self.assertEqual(run.tool_results,[])
