from uuid import uuid4
from unittest.mock import patch
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient
from core import quality_provenance as p
from ai_frameworks.evaluation.models import EvaluationRun, EvaluationResponse, EvaluationMetricResult, QualityDataset, QualityJob
from ai_frameworks.evaluation.quality_contract import digest, deterministic, cases
from enterprise_workflows import schema_five_integration_test as five
from enterprise_workflows.models import Workflow, WorkflowVersion, WorkflowRun
from django.utils import timezone
from core.test_people import ADMIN, people, signed_in

ROOT='/api/quality-provenance/'
OWNER='phase168-owner'
OTHER='phase168-other'

@people()
class QualityProvenanceTests(TestCase):
    def setUp(self):
        env=patch.dict('os.environ',{'RAG_PHASE13_QUOTAS':'0'});env.start();self.addCleanup(env.stop)
        self.client=APIClient();self.client.force_authenticate(user=signed_in(OWNER, ADMIN))
        self.other=APIClient();self.other.force_authenticate(user=signed_in(OTHER, ADMIN))
        self.run=EvaluationRun.objects.create(owner_sub=OWNER,name='PRIVATE_MARKER',schema_version='evaluation-bundle-v2',bundle_sha256='a'*64)
        self.response=EvaluationResponse.objects.create(run=self.run,capture_key='a'*64,case_id='PRIVATE_MARKER',engine='custom',prompt_profile='test',provider='ollama',generation_model='test',top_k=2,threshold=.15,captured_at=timezone.now(),quality_profile='test',source_count=1,citation_required=True)
        self.metric=EvaluationMetricResult.objects.create(response=self.response,metric_name='faithfulness',metric_profile='test-v1',judge_model='test',score=.8,status='success')
        c=dict(case_id='db',question='Which database?',reference='PostgreSQL',document_ids=[1],expected_behavior='answer',expected_phrases=['PostgreSQL'],forbidden_phrases=[],require_citations=True,category='normal')
        self.cases=cases([c]); self.ds=QualityDataset.objects.create(owner_sub=OWNER,name='PRIVATE_MARKER',cases=self.cases,digest=digest(self.cases))
        self.cfg=dict(engines=['custom'],semantic=False,dataset_digest=self.ds.digest,scope_sha256='b'*64)
        self.row=dict(case_id='db',engine='custom',status='success',model='test',expected_behavior='answer',checks=deterministic(c,'PostgreSQL [1]',1,True),semantic=[],capture_ms=10)
        self.base=self.job();self.candidate=self.job()
    def job(self):
        return QualityJob.objects.create(owner_sub=OWNER,dataset=self.ds,request_id=uuid4(),configuration=self.cfg,status='completed',cursor=1,results=[self.row],gate={'status':'pass'})
    def get(self,path,params=None):
        r=self.client.get(ROOT+path,params or {});self.assertEqual(r.status_code,200,r.status_code);self.assertEqual(r['Cache-Control'],'no-store');self.assertNotIn('PRIVATE_MARKER',r.content.decode());return r.json()
    def compare(self): return self.get('comparison/',{'baseline':str(self.base.pk),'candidate':str(self.candidate.pk)})
    def test_catalog(self): self.assertEqual(len(self.get('capabilities/')['engines']),5)
    def test_anonymous(self): self.assertIn(APIClient().get(ROOT+'summary/').status_code,(401,403))
    def test_summary(self): self.assertEqual(self.get('summary/')['historical_metrics'],1)
    def test_historical_list(self): self.assertEqual(self.get('evaluations/')['items'][0]['id'],str(self.run.pk))
    def test_historical_metric(self): self.assertEqual(self.get('evaluations/',{'id':str(self.run.pk)})['items'][0]['metric']['score'],.8)
    def test_review_score(self):
        self.metric.execution_metadata={'score_provisional':True};self.metric.save();self.assertIsNone(self.get('evaluations/',{'id':str(self.run.pk)})['items'][0]['metric']['score'])
    def test_failed_null(self): self.assertIsNone(p.metric('faithfulness','test','failed',None)['score'])
    def test_zero(self): self.assertEqual(p.metric('faithfulness','test','success',0)['score'],0)
    def test_invalid_scores(self):
        for x in (True,float('nan'),float('inf'),-1,2,None): self.assertEqual(p.metric('faithfulness','test','success',x)['status'],'invalid')
    def test_signed_relevancy(self): self.assertEqual(p.metric('answer_relevancy','test','success',-.2)['score'],-.2)
    def test_quality_list(self): self.assertEqual(len(self.get('evaluations/',{'kind':'quality'})['items']),2)
    def test_quality_detail(self): self.assertEqual(self.get('evaluations/',{'kind':'quality','id':str(self.base.pk)})['items'][0]['deterministic_status'],'pass')
    def test_comparison(self): self.assertTrue(self.compare()['compatible'])
    def test_incompatible(self):
        self.candidate.configuration=dict(self.cfg,scope_sha256='c'*64);self.candidate.save();self.assertFalse(self.compare()['compatible'])
    def test_cross_owner(self):
        self.assertEqual(self.other.get(ROOT+'evaluations/',{'id':str(self.run.pk)}).status_code,404)
        self.assertEqual(self.other.get(ROOT+'evaluations/',{'kind':'quality','id':str(self.base.pk)}).status_code,404)
        self.assertEqual(self.other.get(ROOT+'comparison/',{'baseline':str(self.base.pk),'candidate':str(self.candidate.pk)}).status_code,404)
    def test_bad_queries(self):
        for q in ('?limit=51','?offset=501','?kind=bad','?kind=quality&kind=historical','?owner=x','?id=bad'): self.assertEqual(self.client.get(ROOT+'evaluations/'+q).status_code,400)
    def test_read_only(self): self.assertEqual(self.client.post(ROOT+'summary/',{},format='json').status_code,403)
    def test_legacy_pending(self):
        w=Workflow.objects.create(owner_sub=OWNER,name='PRIVATE_MARKER');spec={'schema':1,'steps':['retrieve','synthesize']};v=WorkflowVersion.objects.create(workflow=w,number=1,definition=spec,published=True)
        r=WorkflowRun.objects.create(owner_sub=OWNER,version=v,request_id=uuid4(),definition=spec,inputs={'question':'PRIVATE_MARKER'})
        self.assertEqual(self.get('workflows/'+str(r.pk)+'/')['verification'],'not_available')

class QualityProvenanceExportTests(TransactionTestCase):
    def setUp(self):
        five.SchemaFiveTests.setUp(self)
        for client, owner in ((self.client, five.legacy.OWNER), (self.other, five.legacy.OTHER)):
            client.force_authenticate(user=signed_in(owner, ADMIN))  # Quality records need more than an ordinary user.
    mock=five.SchemaFiveTests.mock
    document=five.SchemaFiveTests.document
    reference=five.SchemaFiveTests.reference
    outcome=five.SchemaFiveTests.outcome
    make_run=five.SchemaFiveTests.make_run
    tick=five.SchemaFiveTests.tick
    approve=five.SchemaFiveTests.approve
    version=five.SchemaFiveTests.version
    submit_export=five.SchemaFiveTests.submit_export
    complete=five.SchemaFiveTests.complete
    def path(self,r,suffix=''): return ROOT+'workflows/'+str(r.pk)+'/'+suffix
    def test_verified_export(self):
        r,row=self.complete();res=self.client.get(self.path(r,'artifact/'));self.assertEqual(res.status_code,200);self.assertEqual(res.data['artifact']['sha256'],row.sha256);self.assertNotIn('payload',res.data['artifact'])
    def test_verified_provenance(self):
        r,row=self.complete();res=self.client.get(self.path(r));self.assertEqual(res.data['verification'],'verified_current_records');self.assertEqual(res.data['provenance']['engine'],'langchain');self.assertEqual(res.data['tool_count'],1);self.assertNotIn('answer',res.data)
    def test_revoked_evidence(self):
        r,row=self.complete();self.doc_a.delete();self.assertEqual(self.client.get(self.path(r,'evidence/')).data['verification'],'unavailable')
    def test_tamper_and_owner(self):
        r,row=self.complete();self.assertEqual(self.other.get(self.path(r,'artifact/')).status_code,404);row.payload=b'{}';row.save(update_fields=['payload']);self.assertEqual(self.client.get(self.path(r,'artifact/')).data['verification'],'unavailable')
