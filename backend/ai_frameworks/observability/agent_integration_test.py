"""PostgreSQL and authenticated API regressions; no external model calls."""
from datetime import timedelta
from uuid import uuid4
from unittest.mock import patch
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate
from chat.durable_models import AgentRun, AgentEvent, AgentApproval
from chat.durable_execution import claim_next, drive, process_one
from chat.durable_views import approval_decision
from chat.multi_execution import drive_multi
from ai_frameworks.langgraph_agent.advanced.controller import Controller
from .agent_metrics import LIMIT, EVENT_LIMIT, APPROVAL_LIMIT
from .agent_views import agents, agent_evaluation
from .models import Execution
from core.test_people import ENGINEER, people, signed_in


def request(method='get', owner='owner-a', data=None):
    r=getattr(APIRequestFactory(),method)('/api/observability/agents/',data,format='json')
    if owner is not None: force_authenticate(r,user=signed_in(owner, ENGINEER))
    return r


def create(**kwargs):
    return AgentRun.objects.create(**{**dict(owner_sub='owner-a',request_id=uuid4(),objective='Calculate 25 * 12.',mode='multi'),**kwargs})


def fixture(result, case):
    return next(c for c in result['cases'] if c['case']==case)


@people('owner-a', roles=(ENGINEER,))
class AgentMetricsAPITests(TestCase):
    def test_anonymous_and_read_only(self):
        for view in (agents,agent_evaluation):
            self.assertIn(view(request(owner=None)).status_code,(401,403))
            self.assertEqual(view(request('post',data={})).status_code,403)
            self.assertEqual(view(request(data={'owner_sub':'owner-b'})).status_code,400)

    def test_owner_isolation_and_privacy(self):
        a=create(objective='private-alpha',answer='private-answer',checkpoint={'data':'private-checkpoint'},sources=[{'text':'private-source'}],error_code='private-error')
        b=create(owner_sub='owner-b',objective='private-beta')
        AgentEvent.objects.create(run=a,sequence=1,payload={'node':'multi_knowledge','status':'completed','tool':'knowledge_search','tool_status':'success','owner_sub':'private-owner','arguments':{'x':'private-arg'},'text':'private-evidence'})
        AgentApproval.objects.create(run=a,tool='knowledge_search',arguments={'question':'private-approval'},checkpoint_digest='f'*64,transport='native',expires_at=timezone.now()+timedelta(minutes=15))
        response=agents(request());self.assertEqual(response.status_code,200);self.assertEqual(response['Cache-Control'],'no-store');self.assertEqual([r['id'] for r in response.data['runs']],[str(a.pk)])
        self.assertNotIn('private-',str(response.data));self.assertNotIn('owner-a',str(response.data));self.assertNotIn(str(b.pk),str(response.data))
        result=agent_evaluation(request()).data;self.assertNotIn('private-',str(result));self.assertNotIn(str(b.pk),str(result));self.assertEqual(result['sample_size'],1)
        self.assertEqual(agents(request(owner='owner-b')).data['runs'][0]['id'],str(b.pk))

    def test_recent_limit_and_per_run_prefetch_bound(self):
        AgentRun.objects.bulk_create([AgentRun(owner_sub='owner-a',request_id=uuid4(),objective='private') for _ in range(LIMIT+1)])
        newest=AgentRun.objects.order_by('-created_at','-pk').first()
        AgentEvent.objects.bulk_create([AgentEvent(run=newest,sequence=i+1,payload={'status':'running'}) for i in range(EVENT_LIMIT+2)])
        AgentApproval.objects.bulk_create([AgentApproval(run=newest,tool='calculator',status='rejected',transport='native',expires_at=timezone.now(),checkpoint_digest='f'*64) for _ in range(APPROVAL_LIMIT+2)])
        # Exact three SELECTs, no per-run lazy queries (owner identity is bound by force_authenticate).
        with self.assertNumQueries(4): result=agents(request()).data
        self.assertEqual(len(result['runs']),LIMIT);self.assertEqual(result['summary']['truncated_runs'],1)
        row=result['runs'][0];self.assertTrue(row['truncated']);self.assertEqual(len(row['events']),EVENT_LIMIT);self.assertEqual(len(row['approvals']),APPROVAL_LIMIT)

    def test_deleted_runs_and_empty_metrics(self):
        r=create();r.delete();result=agents(request()).data
        self.assertEqual(result['runs'],[]);self.assertIsNone(result['summary']['completion_rate']);self.assertIsNone(agent_evaluation(request()).data['pass_rate'])

    def test_historical_events_and_unchanged_cloud_metadata(self):
        r=create(status='completed',finished_at=timezone.now()+timedelta(seconds=3),answer='25 * 12 = 300.')
        AgentEvent.objects.create(run=r,sequence=1,payload={'node':'multi_calculation','status':'completed','tool':'calculator','tool_status':'success','model_call_count':0})
        AgentEvent.objects.create(run=r,sequence=2,payload={'status':'completed','error_code':''})
        e=Execution.objects.create(owner_sub='owner-a',source='chat',started_at=timezone.now(),ended_at=timezone.now(),metadata={'engine':'langgraph','route':'multi'})
        result=agents(request()).data;self.assertIsNone(result['summary']['tool_metrics'][0]['average_ms']);self.assertEqual(result['summary']['tool_metrics'][0]['legacy_outcomes'],1)
        self.assertEqual(fixture(agent_evaluation(request()).data,'arithmetic')['status'],'pass')
        e.refresh_from_db();self.assertEqual(e.metadata,{'engine':'langgraph','route':'multi'});self.assertEqual(Execution.objects.count(),1)

    def test_latest_fixture_scoring_not_cherry_picked(self):
        r=create(status='completed',finished_at=timezone.now()+timedelta(seconds=1),answer='25 * 12 = 300.')
        AgentEvent.objects.create(run=r,sequence=1,payload={'node':'multi_calculation','status':'completed','tool':'calculator','tool_status':'success','model_call_count':0})
        AgentEvent.objects.create(run=r,sequence=2,payload={'status':'completed'})
        newer=create();result=agent_evaluation(request()).data
        self.assertEqual(fixture(result,'arithmetic')['run_id'],str(newer.pk));self.assertEqual(fixture(result,'arithmetic')['status'],'unscored');self.assertEqual(result['scored'],0)


@people('owner-a', roles=(ENGINEER,))
class AgentTimingDriverTests(TransactionTestCase):
    def setUp(self):
        env=patch.dict('os.environ',{'RAG_AGENT_TOOL_TRANSPORT':'native'});env.start();self.addCleanup(env.stop)

    def test_multi_driver_measures_real_native_calculator(self):
        r=create();self.assertTrue(process_one());r.refresh_from_db();self.assertEqual(r.status,'completed')
        row=agents(request()).data['runs'][0];self.assertTrue(row['trace_complete']);self.assertEqual(len(row['tools']),1)
        self.assertTrue(row['tools'][0]['tool_dispatched']);self.assertGreaterEqual(row['tools'][0]['tool_dispatch_ms'],0);self.assertGreaterEqual(row['tools'][0]['node_duration_ms'],row['tools'][0]['tool_dispatch_ms'])
        self.assertEqual(fixture(agent_evaluation(request()).data,'arithmetic')['status'],'pass')

    def test_single_driver_measures_dispatch(self):
        r=create(mode='single',objective='Calculate 2+2');self.assertEqual(claim_next(),r.pk)
        decisions=iter(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}','{"action":"final"}'])
        drive(r.pk,lambda *a,**kw:Controller(*a,**kw,model=lambda s,p:next(decisions) if p=='planning' else '4'))
        r.refresh_from_db();self.assertEqual(r.status,'completed');row=agents(request()).data['runs'][0]
        self.assertTrue(row['trace_complete']);self.assertEqual(len(row['tools']),1);self.assertTrue(row['tools'][0]['tool_dispatched']);self.assertIn('tool_dispatch_ms',row['tools'][0]);self.assertTrue(all('node_duration_ms' in e for e in row['nodes']))

    def test_manual_preparation_and_consumption(self):
        r=create(approval_policy='manual',objective='Calculate 45 * 12.');self.assertTrue(process_one());r.refresh_from_db();self.assertEqual(r.status,'awaiting_approval')
        row=agents(request()).data['runs'][0];self.assertEqual(row['tools'],[]);self.assertEqual(len(row['preparation_ms']),1);self.assertEqual(row['approvals'][0]['status'],'pending')
        a=r.approvals.get();self.assertEqual(approval_decision(request('post',data={'decision':'approve'}),r.pk,a.pk).status_code,200)
        self.assertTrue(process_one());r.refresh_from_db();self.assertEqual(r.status,'completed');row=agents(request()).data['runs'][0]
        self.assertEqual(len(row['tools']),1);self.assertTrue(row['approvals'][0]['consumed']);self.assertIsNotNone(row['approvals'][0]['decision_ms']);self.assertIsNotNone(row['approvals'][0]['resume_ms']);self.assertEqual(fixture(agent_evaluation(request()).data,'manual-approve')['status'],'pass')

    def test_manual_reject_no_dispatch(self):
        r=create(approval_policy='manual',objective='Calculate 55 * 12.');self.assertTrue(process_one());a=r.approvals.get()
        self.assertEqual(approval_decision(request('post',data={'decision':'reject'}),r.pk,a.pk).status_code,200)
        r.refresh_from_db();self.assertEqual(r.error_code,'approval_rejected');row=agents(request()).data['runs'][0]
        self.assertEqual(row['tools'],[]);self.assertEqual(row['security_denials'],0);self.assertFalse(row['approvals'][0]['consumed']);self.assertEqual(fixture(agent_evaluation(request()).data,'manual-reject')['status'],'pass')

    def test_failed_native_tool_is_measured(self):
        r=create(objective='Calculate 1 / 0.');self.assertTrue(process_one());r.refresh_from_db();self.assertEqual(r.status,'failed')
        row=agents(request()).data['runs'][0];self.assertEqual(len(row['tools']),1);self.assertEqual(row['tools'][0]['tool_status'],'error');self.assertTrue(row['tools'][0]['tool_dispatched']);self.assertIn('tool_dispatch_ms',row['tools'][0])
