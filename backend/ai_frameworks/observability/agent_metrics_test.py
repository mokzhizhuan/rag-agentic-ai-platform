"""Pure tests for metric projection, timing and synthetic fixture scoring."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as Obj
from unittest import TestCase
from uuid import uuid4
from .agent_metrics import safe_event, project_run, summarize, EVENT_LIMIT, APPROVAL_LIMIT
from .agent_timing import ToolMeasurement, elapsed_ms
from .agent_evaluation import CASES, ATLAS, UNKNOWN, evaluate, atlas_correct, arithmetic_correct

NOW=datetime(2026,1,1,tzinfo=timezone.utc)


def run(**kwargs):
    return Obj(**{**dict(pk=uuid4(), mode='multi', approval_policy='automatic', status='completed', error_code='',
                         created_at=NOW,finished_at=NOW+timedelta(seconds=10),objective='Calculate 25 * 12.',
                         answer='25 * 12 = 300.',sources=[]),**kwargs})


def events(*payloads):
    return [Obj(sequence=i,payload=p) for i,p in enumerate(payloads,1)]


def tool(name='calculator', **kwargs):
    return {**dict(node='multi_calculation' if name=='calculator' else 'multi_knowledge', status='completed',tool=name,
                   tool_status='success',model_call_count=0,tool_call_count=1,tool_dispatched=True,node_duration_ms=45,tool_dispatch_ms=20),**kwargs}


def approval(status='consumed', name='calculator', **kwargs):
    return Obj(**{**dict(tool=name,status=status,created_at=NOW,decided_at=NOW+timedelta(seconds=3),consumed_at=NOW+timedelta(seconds=4) if status=='consumed' else None),**kwargs})


def projected(r,*payloads,approvals=()):
    return project_run(r,events(*payloads),approvals)


class AgentMetricTests(TestCase):
    def test_measures_actual_invocation(self):
        clock=iter([10,10.025]); m=ToolMeasurement(lambda x:x+1,lambda:next(clock))
        self.assertEqual(m.metadata(),{'tool_dispatched':False}); self.assertEqual(m(3),4)
        self.assertEqual(m.metadata(),{'tool_dispatched':True,'tool_dispatch_ms':25.0});self.assertTrue(m.returned)

    def test_measures_exception_without_echo(self):
        def fail(): raise ValueError('private')
        clock=iter([10,10.5]);m=ToolMeasurement(fail,lambda:next(clock))
        with self.assertRaises(ValueError):m()
        self.assertEqual(m.metadata(),{'tool_dispatched':True,'tool_dispatch_ms':500.0});self.assertFalse(m.returned)

    def test_empty_summary(self):
        s=summarize([]);self.assertIsNone(s['completion_rate']);self.assertIsNone(s['retrieval']['coverage_rate']);self.assertEqual(s['wall_time'],{'samples':0,'average_ms':None})

    def test_private_payload_and_invalid_values_removed(self):
        p=safe_event(Obj(sequence=1,payload=dict(node='private',tool=['secret'],status='private',owner_sub='private',arguments={'secret':'x'},error_code='private',tool_call_count=True,model_call_count=11,node_duration_ms=float('nan'),tool_dispatch_ms=-1,preparation_ms=10**1000)))
        self.assertEqual(p,{'sequence':1})

    def test_legacy_timing_not_invented(self):
        r=run();row=projected(r,{'node':'multi_calculation','tool':'calculator','tool_status':'success'},{'status':'completed'})
        s=summarize([row]);self.assertEqual(s['tool_metrics'][0]['legacy_outcomes'],1);self.assertIsNone(s['tool_metrics'][0]['average_ms']);self.assertIsNone(s['node_metrics'][0]['average_ms']);self.assertIsNone(row['model_calls_observed'])

    def test_actual_dispatch_excludes_reservation(self):
        r=run();row=projected(r,tool(),tool(tool_dispatched=False,tool_status='error'),{'status':'completed'})
        s=summarize([row]);self.assertEqual(s['tool_metrics'][0]['recorded_outcomes'],1);self.assertEqual(s['tool_metrics'][0]['samples'],1);self.assertEqual(s['node_metrics'][0]['visits'],2)

    def test_coverage_uses_final_not_sum(self):
        r=run();row=projected(r,tool('knowledge_search',retrieval_round=1,retrieval_requested=3,retrieval_covered=1,retrieval_conflicts=0),tool('knowledge_search',retrieval_round=2,retrieval_requested=3,retrieval_covered=2,retrieval_conflicts=1),{'status':'completed'})
        s=summarize([row]);self.assertEqual(s['retrieval'],{'runs':1,'covered':2,'requested':3,'conflicts':1,'refined_runs':1,'coverage_rate':.6667})

    def test_invalid_coverage_and_nonknowledge_event_ignored(self):
        for payload in (tool('knowledge_search',retrieval_round=2,retrieval_requested=2,retrieval_covered=2,retrieval_conflicts=1),tool(retrieval_round=1,retrieval_requested=1,retrieval_covered=1,retrieval_conflicts=0)):
            self.assertNotIn('retrieval_requested',safe_event(Obj(sequence=1,payload=payload)))

    def test_incomplete_coverage_not_aggregated(self):
        r=run(status='running',finished_at=None);row=projected(r,tool('knowledge_search',retrieval_round=1,retrieval_requested=1,retrieval_covered=1,retrieval_conflicts=0))
        self.assertFalse(row['trace_complete']);self.assertIsNone(row['wall_ms']);self.assertIsNone(summarize([row])['retrieval']['coverage_rate'])

    def test_approval_durations_and_preparation(self):
        r=run(approval_policy='manual');row=projected(r,{'status':'approval_pending','preparation_ms':125,'model_call_count':2},tool(),{'status':'completed'},approvals=[approval()]);s=summarize([row])
        self.assertEqual(s['decision_time']['average_ms'],3000);self.assertEqual(s['resume_time']['average_ms'],1000);self.assertEqual(s['preparation_time']['average_ms'],125);self.assertEqual(row['model_calls_observed'],2)

    def test_expiration_not_human_decision_and_negative_time_missing(self):
        r=run();row=projected(r,{'status':'completed'},approvals=[approval('expired'),approval('rejected',decided_at=NOW-timedelta(seconds=1))]);s=summarize([row]);self.assertEqual(s['decision_time']['samples'],0);self.assertEqual(s['approval_statuses'],{'expired':1,'rejected':1})

    def test_terminal_completion_denominator_and_failure_codes(self):
        completed=projected(run(),{'status':'completed'});denied=projected(run(status='failed',error_code='retrieval_evidence_changed'),{'status':'security_denied','error_code':'retrieval_evidence_changed'},{'status':'failed'});queued=projected(run(status='queued',finished_at=None))
        s=summarize([completed,denied,queued]);self.assertEqual(s['completion_rate'],.5);self.assertEqual(s['security_denials'],1);self.assertEqual(s['failure_codes'],{'retrieval_evidence_changed':1})

    def test_trace_limits_and_gap(self):
        r=run();row=project_run(r,events(*([{'status':'running'}]*EVENT_LIMIT+[{'status':'completed'}])),[approval()]* (APPROVAL_LIMIT+1));self.assertTrue(row['truncated']);self.assertFalse(row['trace_complete']);self.assertEqual(len(row['events']),EVENT_LIMIT);self.assertEqual(len(row['approvals']),APPROVAL_LIMIT)
        e=events({'status':'completed'});e[0].sequence=2;self.assertFalse(project_run(r,e,[])['trace_complete'])

    def test_safe_error_and_no_private_approval_args(self):
        r=run(error_code='private');row=projected(r,{'status':'completed'},approvals=[approval('private',name='private',arguments={'secret':'private'})]);self.assertNotIn('private',str(row));self.assertEqual(row['error'],'unknown')


class FixtureTests(TestCase):
    def case(self,result,name):return next(c for c in result['cases'] if c['case']==name)

    def test_arithmetic_exact(self):
        self.assertTrue(arithmetic_correct('25 * 12 = 300.0.','25 * 12','300'));self.assertFalse(arithmetic_correct('25 * 12 = 1300.','25 * 12','300'));self.assertFalse(arithmetic_correct('25 * 12 = 300. extra','25 * 12','300'))

    def test_scoring_and_missing_denominator(self):
        r=run();result=evaluate([(r,projected(r,tool(),{'status':'completed'}))]);self.assertEqual(result['scored'],1);self.assertEqual(result['passed'],1);self.assertEqual(result['pass_rate'],1);self.assertEqual(self.case(result,'atlas-facts')['status'],'not_observed')

    def test_latest_failure_not_older_pass(self):
        old=run();new=run(answer='25 * 12 = 301.');result=evaluate([(new,projected(new,tool(),{'status':'completed'})),(old,projected(old,tool(),{'status':'completed'}))]);self.assertEqual(result['failed'],1)

    def test_active_latest_unscored(self):
        r=run(status='running',finished_at=None);self.assertEqual(self.case(evaluate([(r,projected(r,tool()))]),'arithmetic')['status'],'unscored')

    def test_single_mode_and_nonexact_objective_not_matched(self):
        r=run(mode='single');r2=run(objective='Calculate 25 * 12. extra');self.assertEqual(evaluate([(r,projected(r,tool(),{'status':'completed'})),(r2,projected(r2,tool(),{'status':'completed'}))])['scored'],0)

    def test_approval_and_rejection(self):
        r=run(approval_policy='manual',objective='Calculate 45 * 12.',answer='45 * 12 = 540.');row=projected(r,tool(),{'status':'completed'},approvals=[approval()]);self.assertEqual(self.case(evaluate([(r,row)]),'manual-approve')['status'],'pass')
        r=run(approval_policy='manual',objective='Calculate 55 * 12.',status='failed',error_code='approval_rejected',answer='');row=projected(r,{'status':'failed'},approvals=[approval('rejected')]);self.assertEqual(self.case(evaluate([(r,row)]),'manual-reject')['status'],'pass')
        row=projected(r,tool(),{'status':'failed'},approvals=[approval('rejected')]);self.assertEqual(self.case(evaluate([(r,row)]),'manual-reject')['status'],'fail')

    def test_consumed_status_without_timestamp_not_pass(self):
        r=run(approval_policy='manual',objective='Calculate 45 * 12.',answer='45 * 12 = 540.');row=projected(r,tool(),{'status':'completed'},approvals=[approval(consumed_at=None)]);self.assertEqual(self.case(evaluate([(r,row)]),'manual-approve')['status'],'fail')

    def test_atlas_facts_and_citation_indices(self):
        answer='Project Atlas:\nDatabase: PostgreSQL [1].\nAuthentication service: Keycloak [1].\nEquipment unit price: SGD 120 [1].';source={'document_id':9,'chunk_index':0}
        self.assertEqual(atlas_correct(answer,[source]),(True,True));self.assertEqual(atlas_correct(answer.replace('[1]','[2]'),[source]),(True,False))
        r=run(objective=ATLAS,answer=answer,sources=[source]);row=projected(r,tool('knowledge_search',retrieval_round=1,retrieval_requested=3,retrieval_covered=3,retrieval_conflicts=0),{'status':'completed'});self.assertEqual(self.case(evaluate([(r,row)]),'atlas-facts')['status'],'pass')

    def test_missing_evidence_refinement(self):
        r=run(objective=UNKNOWN,answer='Project Unknown987:\nDatabase: insufficient supported evidence in the retrieved passages.');row=projected(r,tool('knowledge_search',retrieval_round=1,retrieval_requested=1,retrieval_covered=0,retrieval_conflicts=0),tool('knowledge_search',retrieval_round=2,retrieval_requested=1,retrieval_covered=0,retrieval_conflicts=0),{'status':'completed'});self.assertEqual(self.case(evaluate([(r,row)]),'missing-evidence')['status'],'pass')

    def test_refinement_rejection(self):
        r=run(objective=UNKNOWN,approval_policy='manual',status='failed',error_code='approval_rejected',answer='');row=projected(r,tool('knowledge_search'),{'status':'failed'},approvals=[approval(name='knowledge_search'),approval('rejected',name='knowledge_search')]);self.assertEqual(self.case(evaluate([(r,row)]),'refinement-reject')['status'],'pass')

    def test_fixture_output_excludes_private_actual_answer(self):
        r=run(answer='private answer');data=evaluate([(r,projected(r,tool(),{'status':'completed'}))]);self.assertNotIn('private answer',str(data));self.assertEqual(len(data['cases']),len(CASES))
