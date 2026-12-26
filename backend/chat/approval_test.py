"""PostgreSQL acceptance tests; deterministic model doubles, real durable driver."""
from datetime import timedelta
from uuid import uuid4
from unittest.mock import patch
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate
from ai_frameworks.langgraph_agent.advanced.controller import Controller
from .durable_models import AgentRun
from .durable_execution import claim_next, drive, cancel_run, process_one
from .durable_views import approval_decision, run_detail, runs
from .multi_execution import drive_multi
from core.test_people import people, signed_in

@people("owner-a", "owner-b")
class ApprovalTests(TransactionTestCase):
    def setUp(self):
        self.env=patch.dict('os.environ',{'RAG_AGENT_TOOL_TRANSPORT':'native'}); self.env.start(); self.addCleanup(self.env.stop)
    def create(self,**kw):
        return AgentRun.objects.create(**{**dict(owner_sub='owner-a',request_id=uuid4(),objective='Calculate 2+2.',mode='multi',approval_policy='manual'),**kw})
    def request(self,method='post',body=None,owner='owner-a'):
        req=getattr(APIRequestFactory(),method)('/',body,format='json')
        if owner: force_authenticate(req,user=signed_in(owner))
        return req
    def decide(self,r,a,decision='approve',owner='owner-a'):
        return approval_decision(self.request(body={'decision':decision},owner=owner),r.pk,a.pk)
    def pause(self,r):
        self.assertEqual(claim_next(),r.pk); drive_multi(r.pk); r.refresh_from_db(); self.assertEqual(r.status,'awaiting_approval'); self.assertFalse(r.in_flight); return r.approvals.get(status='pending')
    def test_multi_approve(self):
        r=self.create(); a=self.pause(r); self.assertEqual(a.arguments,{'expression':'2+2'}); self.assertEqual(r.checkpoint['tool_calls'],0); self.assertEqual(self.decide(r,a).status_code,200); self.assertTrue(process_one()); r.refresh_from_db(); a.refresh_from_db(); self.assertEqual((r.status,a.status),('completed','consumed')); self.assertIn('4',r.answer)
    def test_reject(self):
        r=self.create(); a=self.pause(r); self.assertEqual(self.decide(r,a,'reject').status_code,200); r.refresh_from_db(); a.refresh_from_db(); self.assertEqual((r.status,r.error_code,a.status),('failed','approval_rejected','rejected')); self.assertFalse(r.events.filter(payload__node='multi_calculation').exists())
    def test_unauthorized_and_anonymous(self):
        r=self.create(); a=self.pause(r); self.assertEqual(self.decide(r,a,owner='owner-b').status_code,404); self.assertIn(self.decide(r,a,owner=None).status_code,(401,403)); self.assertEqual(run_detail(self.request('get',owner='owner-b'),r.pk).status_code,404); a.refresh_from_db(); self.assertEqual(a.status,'pending')
    def test_duplicate_approval(self):
        r=self.create(); a=self.pause(r); self.assertEqual(self.decide(r,a).status_code,200); self.assertEqual(self.decide(r,a).status_code,409); self.assertTrue(process_one()); self.assertEqual(self.decide(r,a).status_code,409); self.assertEqual(r.events.filter(payload__node='multi_calculation').count(),1)
    def test_cancel_pending(self):
        r=self.create(); a=self.pause(r); cancel_run('owner-a',r.pk); r.refresh_from_db(); a.refresh_from_db(); self.assertEqual((r.status,a.status),('cancelled','cancelled')); self.assertEqual(self.decide(r,a).status_code,409)
    def test_cancel_approved(self):
        r=self.create(); a=self.pause(r); self.decide(r,a); cancel_run('owner-a',r.pk); a.refresh_from_db(); self.assertEqual(a.status,'cancelled'); self.assertFalse(process_one())
    def test_expired_pending(self):
        r=self.create(); a=self.pause(r); a.expires_at=timezone.now()-timedelta(seconds=1); a.save(update_fields=['expires_at']); self.assertFalse(process_one()); r.refresh_from_db(); a.refresh_from_db(); self.assertEqual((r.error_code,a.status),('approval_expired','expired'))
    def test_expired_approved(self):
        r=self.create(); a=self.pause(r); self.decide(r,a); a.expires_at=timezone.now()-timedelta(seconds=1); a.save(update_fields=['expires_at']); self.assertFalse(process_one()); r.refresh_from_db(); self.assertEqual(r.error_code,'approval_expired')
    def test_changed_arguments(self):
        r=self.create(); a=self.pause(r); a.arguments={'expression':'9+9'}; a.save(update_fields=['arguments']); self.assertEqual(self.decide(r,a).status_code,409); r.refresh_from_db(); self.assertEqual(r.error_code,'approval_state_changed')
    def test_changed_checkpoint_after_approval(self):
        r=self.create(); a=self.pause(r); self.decide(r,a); r.refresh_from_db(); r.checkpoint['model_calls']=1; r.save(update_fields=['checkpoint']); self.assertTrue(process_one()); r.refresh_from_db(); self.assertEqual(r.error_code,'approval_state_changed')
    def test_transport_changed(self):
        r=self.create(); a=self.pause(r); self.decide(r,a)
        with patch.dict('os.environ',{'RAG_AGENT_TOOL_TRANSPORT':'mcp'}): self.assertTrue(process_one())
        r.refresh_from_db(); self.assertEqual(r.error_code,'approval_state_changed')
    def test_worker_other_run_and_recovery(self):
        r=self.create(); a=self.pause(r); other=self.create(owner_sub='owner-b',approval_policy='automatic'); self.assertTrue(process_one()); other.refresh_from_db(); self.assertEqual(other.status,'completed'); self.assertFalse(process_one()); self.decide(r,a); self.assertEqual(claim_next(),r.pk); self.assertEqual(claim_next(),r.pk); self.assertTrue(process_one()); r.refresh_from_db(); self.assertEqual(r.status,'completed')
    def test_dependent_two_approvals(self):
        r=self.create(objective='Calculate 15 * 4 first, then subtract 10 from the result.'); a=self.pause(r); self.decide(r,a); self.assertTrue(process_one()); r.refresh_from_db(); self.assertEqual(r.status,'awaiting_approval'); b=r.approvals.get(status='pending'); self.assertNotEqual(a.pk,b.pk); self.assertEqual(b.arguments,{'expression':'(60) - 10'}); self.decide(r,b); self.assertTrue(process_one()); r.refresh_from_db(); self.assertEqual(r.status,'completed'); self.assertIn('50',r.answer); self.assertEqual(r.approvals.filter(status='consumed').count(),2)
    def test_single_mcp_approval(self):
        with patch.dict('os.environ',{'RAG_AGENT_TOOL_TRANSPORT':'mcp'}):
            r=self.create(mode='single'); self.assertEqual(claim_next(),r.pk); decisions=iter(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}','{"action":"final"}'])
            factory=lambda *a,**kw:Controller(*a,**kw,model=lambda s,p:next(decisions) if p=='planning' else '4')
            drive(r.pk,factory); r.refresh_from_db(); a=r.approvals.get(status='pending'); self.assertEqual(r.status,'awaiting_approval'); self.assertEqual(a.transport,'mcp'); self.assertFalse(r.events.filter(payload__node='advanced_tool').exists()); self.decide(r,a); self.assertEqual(claim_next(),r.pk); drive(r.pk,factory); r.refresh_from_db(); self.assertEqual(r.status,'completed'); self.assertTrue(r.events.filter(payload__tool_transport='mcp',payload__tool_status='success').exists())
    def test_multi_mcp_approval(self):
        with patch.dict('os.environ',{'RAG_AGENT_TOOL_TRANSPORT':'mcp'}):
            r=self.create(); a=self.pause(r); self.assertEqual(a.transport,'mcp'); self.decide(r,a); self.assertTrue(process_one()); r.refresh_from_db(); self.assertEqual(r.status,'completed'); self.assertTrue(r.events.filter(payload__tool_transport='mcp',payload__tool_status='success').exists())
    def test_policy_idempotency_and_injection(self):
        body=dict(objective='Calculate 2+2.',request_id=str(uuid4()),approval_policy='manual'); self.assertEqual(runs(self.request(body=body)).status_code,202); self.assertEqual(runs(self.request(body={**body,'approval_policy':'automatic'})).status_code,409); self.assertEqual(runs(self.request(body={**body,'approval_policy':'invalid'})).status_code,400)
    def test_pending_counts_and_cannot_delete(self):
        r=self.create(); self.pause(r); self.assertEqual(run_detail(self.request('delete'),r.pk).status_code,409); self.create(); body=dict(objective='Calculate 3+3.',request_id=str(uuid4())); self.assertEqual(runs(self.request(body=body)).status_code,429)
    def test_uncertain_consumed_never_replayed(self):
        r=self.create(); a=self.pause(r); self.decide(r,a); r.refresh_from_db(); a.refresh_from_db(); a.status='consumed'; a.save(update_fields=['status']); r.status='running'; r.in_flight=True; r.save(update_fields=['status','in_flight']); self.assertFalse(process_one()); r.refresh_from_db(); self.assertEqual(r.error_code,'uncertain_execution')

    def test_security_pending_expiry_extension_denied(self):
        r=self.create(); a=self.pause(r)
        a.expires_at+=timedelta(minutes=10); a.save(update_fields=['expires_at'])
        self.assertEqual(self.decide(r,a).status_code,409)
        r.refresh_from_db(); a.refresh_from_db()
        self.assertEqual((r.status,r.error_code,a.status),('failed','approval_state_changed','cancelled'))
        self.assertIsNone(a.consumed_at)
        self.assertTrue(r.events.filter(payload__status='security_denied').exists())

    def test_security_approved_expiry_extension_denied(self):
        r=self.create(); a=self.pause(r); self.assertEqual(self.decide(r,a).status_code,200)
        a.refresh_from_db(); a.expires_at+=timedelta(minutes=10); a.save(update_fields=['expires_at'])
        self.assertTrue(process_one()); r.refresh_from_db(); a.refresh_from_db()
        self.assertEqual((r.status,r.error_code),('failed','approval_state_changed'))
        self.assertIsNone(a.consumed_at)
        self.assertFalse(r.events.filter(payload__node='multi_calculation').exists())

    def test_security_digest_cannot_transfer_to_new_approval(self):
        r=self.create(); a=self.pause(r)
        from .durable_models import AgentApproval
        a.status='cancelled'; a.save(update_fields=['status'])
        b=AgentApproval.objects.create(run=r,tool=a.tool,arguments=a.arguments,transport=a.transport,
                                       checkpoint_digest=a.checkpoint_digest,expires_at=a.expires_at)
        self.assertEqual(self.decide(r,b).status_code,409)
        r.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((r.status,r.error_code,b.status),('failed','approval_state_changed','cancelled'))
        self.assertIsNone(b.consumed_at)

    def test_security_open_approval_cannot_be_bypassed_by_policy_change(self):
        r=self.create(); a=self.pause(r); self.assertEqual(self.decide(r,a).status_code,200)
        r.refresh_from_db(); r.approval_policy='automatic'; r.save(update_fields=['approval_policy'])
        self.assertTrue(process_one());r.refresh_from_db();a.refresh_from_db()
        self.assertEqual((r.status,r.error_code),('failed','approval_state_changed'))
        self.assertIsNone(a.consumed_at)
        self.assertFalse(r.events.filter(payload__node='multi_calculation').exists())

    def test_security_credential_objective_never_queued(self):
        credential='sk-proj-'+'x'*40
        body=dict(objective='Use this credential '+credential,request_id=str(uuid4()),approval_policy='manual')
        response=runs(self.request(body=body))
        self.assertEqual(response.status_code,400); self.assertNotIn(credential,repr(response.data))
        self.assertFalse(AgentRun.objects.exists())
