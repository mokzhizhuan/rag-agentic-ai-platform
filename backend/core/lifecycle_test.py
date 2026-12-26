import os
from unittest.mock import patch
from uuid import uuid4
from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from core import lifecycle
from chat.durable_models import AgentRun, AgentApproval, AgentEvent
from artifacts.jobs import GenerationJob
from enterprise_workflows.models import Workflow, WorkflowVersion, WorkflowRun, WorkflowArtifact
from ai_frameworks.evaluation.models import QualityDataset, QualityJob
from knowledge.models import KnowledgeDocument
from core.test_people import ENGINEER, people, signed_in

ROOT='/api/lifecycle/'

@people('phase167-owner-a', roles=(ENGINEER,))
class LifecycleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner='phase167-owner-a'; cls.other='phase167-owner-b'
        cls.ids={}
        for owner in (cls.owner,cls.other):
            w=Workflow.objects.create(owner_sub=owner,name=f'Workflow for {owner}')
            v=WorkflowVersion.objects.create(workflow=w,number=1,definition={},published=True)
            r=WorkflowRun.objects.create(owner_sub=owner,version=v,request_id=uuid4(),definition={},inputs={'question':'PRIVATE_MARKER'},status='completed',finished_at=timezone.now(),events=[{'status':'step_completed','at':timezone.now().isoformat(),'secret':'PRIVATE_MARKER'}])
            g=GenerationJob.objects.create(owner_sub=owner,prompt='PRIVATE_MARKER',provider='ollama',output_format='txt',status='completed',percent=100,started_at=timezone.now(),finished_at=timezone.now())
            WorkflowArtifact.objects.create(run=r,job=g,format='txt',source_digest='x'*64,payload=b'PRIVATE_MARKER')
            a=AgentRun.objects.create(owner_sub=owner,request_id=uuid4(),objective='PRIVATE_MARKER',status='failed',error_code='PRIVATE_MARKER')
            AgentEvent.objects.create(run=a,sequence=1,payload={'status':'running','secret':'PRIVATE_MARKER'})
            p=AgentApproval.objects.create(run=a,tool='calculator',arguments={'private':'PRIVATE_MARKER'},checkpoint_digest='x'*64,transport='native',status='consumed',expires_at=timezone.now()+timedelta(minutes=1),consumed_at=timezone.now())
            d=QualityDataset.objects.create(owner_sub=owner,name='PRIVATE_MARKER',cases=[],digest='x'*64)
            q=QualityJob.objects.create(owner_sub=owner,dataset=d,request_id=uuid4(),configuration={},status='interrupted',error_code='uncertain_execution')
            k=KnowledgeDocument.objects.create(owner_sub=owner,filename='PRIVATE_MARKER',file='private.txt',byte_size=1,status='ready')
            cls.ids[owner]=dict(workflow=r.pk,generation=g.pk,agent=a.pk,approval=p.pk,quality=q.pk,ingestion=k.pk)
    def setUp(self):
        self.client=APIClient(); self.client.force_authenticate(user=signed_in(self.owner, ENGINEER))
    def get(self,path,params=None):
        response=self.client.get(ROOT+path,params or {})
        self.assertEqual(response.status_code,200,response.status_code)
        self.assertEqual(response['Cache-Control'],'no-store')
        self.assertNotIn('PRIVATE_MARKER',response.content.decode())
        return response.json()
    def test_catalog(self):
        self.assertEqual(len(self.get('capabilities/')['kinds']),6)
    def test_anonymous(self):
        client=APIClient()
        for path in ('capabilities/','summary/','activities/','diagnostics/','activities/agent/'+str(self.ids[self.owner]['agent'])+'/'):
            self.assertIn(client.get(ROOT+path).status_code,(401,403))
    def test_summary(self):
        data=self.get('summary/'); self.assertEqual(data['total'],6)
        self.assertEqual(sum(x['counts']['completed'] for x in data['subsystems']),4)
    def test_list_and_pagination(self):
        first=self.get('activities/',{'limit':2}); second=self.get('activities/',{'limit':4,'offset':2,'to':first['to_at'],'from':first['from_at']})
        self.assertEqual(first['next_offset'],2)
        self.assertEqual(len({(r['kind'],r['id']) for r in first['items']+second['items']}),6)
    def test_filters(self):
        self.assertEqual(self.get('activities/',{'kind':'ingestion','status':'completed'})['items'][0]['kind'],'ingestion')
        self.assertEqual(self.get('summary/',{'status':'unknown'})['total'],0)
    def test_invalid_filters(self):
        for query in ('?owner=x','?limit=51','?offset=501','?kind=bad','?status=bad','?kind=agent&kind=quality','?from=2020-01-01','?to=invalid'):
            self.assertEqual(self.client.get(ROOT+'activities/'+query).status_code,400)
    def test_details_all_kinds(self):
        for kind,pk in self.ids[self.owner].items():
            self.assertEqual(self.get(f'activities/{kind}/{pk}/')['activity']['id'],str(pk))
    def test_cross_owner(self):
        for kind,pk in self.ids[self.other].items():
            for suffix in ('/','/timeline/'):
                self.assertEqual(self.client.get(ROOT+f'activities/{kind}/{pk}'+suffix).status_code,404)
    def test_correlations(self):
        ids=self.ids[self.owner]
        self.assertEqual(self.get(f"activities/workflow/{ids['workflow']}/")['related'],[{'kind':'generation','id':str(ids['generation'])}])
        self.assertEqual(self.get(f"activities/approval/{ids['approval']}/")['related'],[{'kind':'agent','id':str(ids['agent'])}])
    def test_timelines(self):
        for kind,pk in self.ids[self.owner].items():
            data=self.get(f'activities/{kind}/{pk}/timeline/'); self.assertFalse(data['history_complete']); self.assertEqual(data['events'][0]['event'],'created')
    def test_diagnostics(self):
        data=self.get('diagnostics/'); self.assertFalse(data['resource_attribution']); self.assertEqual(sum(x['sampled'] for x in data['subsystems']),6)
    def test_read_only_and_query_budget(self):
        # Measure lifecycle retrieval independently of quota counter SQL, even
        # when the full regression inherits the optimized runtime environment.
        with patch.dict(os.environ, {'RAG_PHASE13_QUOTAS': '0'}):
            with self.assertNumQueries(7): self.get('activities/')
        self.assertEqual(self.client.post(ROOT+'activities/',{},format='json').status_code,403)
        self.assertEqual(AgentRun.objects.count(),2)

    def test_workflow_name_and_version_owner_scoped(self):
        pk=self.ids[self.owner]['workflow']
        self.assertEqual(self.get(f'activities/workflow/{pk}/')['activity']['name'], f'Workflow for {self.owner} · v1')
        self.assertEqual(self.get('activities/', {'kind':'workflow'})['items'][0]['name'], f'Workflow for {self.owner} · v1')

    def test_foreign_workflow_metadata_never_projected(self):
        pk=self.ids[self.owner]['workflow']
        other=WorkflowRun.objects.get(pk=self.ids[self.other]['workflow'])
        WorkflowRun.objects.filter(pk=pk).update(version=other.version)
        self.assertIsNone(self.get(f'activities/workflow/{pk}/')['activity']['name'])
