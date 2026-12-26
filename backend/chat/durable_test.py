from uuid import uuid4
from unittest.mock import patch
from django.test import TransactionTestCase
from rest_framework.test import APIRequestFactory, force_authenticate
from ai_frameworks.langgraph_agent.advanced.controller import Controller
from .durable_models import AgentRun
from .durable_execution import claim_next, drive, cancel_run
from .durable_views import runs, run_detail, run_cancel
from core.test_people import people, signed_in

@people("owner-a", "owner-b")
class DurableTests(TransactionTestCase):
    def setUp(self): self.factory=APIRequestFactory()
    def req(self, method, data=None, owner='owner-a'):
        r=getattr(self.factory,method)('/api/chat/agent-runs/',data,format='json')
        if owner: force_authenticate(r,user=signed_in(owner))
        return r
    def create(self, **kw):
        return AgentRun.objects.create(**{**dict(owner_sub='owner-a',request_id=uuid4(),objective='Calculate 2+2'),**kw})
    def test_idempotency(self):
        body={'objective':'Calculate 2+2','request_id':str(uuid4())}
        a=runs(self.req('post',body)); b=runs(self.req('post',body))
        self.assertEqual(a.status_code,202); self.assertEqual(a.data['id'],b.data['id']); self.assertEqual(AgentRun.objects.count(),1)
        self.assertEqual(runs(self.req('post',{**body,'objective':'Different'})).status_code,409)
    def test_owner(self):
        r=self.create(); self.assertEqual(run_detail(self.req('get',owner='owner-b'),r.pk).status_code,404)
        self.assertEqual(run_cancel(self.req('post',owner='owner-b'),r.pk).status_code,404)
        self.assertEqual(runs(self.req('get',owner='owner-b')).data['runs'],[])
    def test_anonymous(self): self.assertIn(runs(self.req('get',owner=None)).status_code,(401,403))
    def test_injected_owner(self): self.assertEqual(runs(self.req('post',{'objective':'test','request_id':str(uuid4()),'owner_sub':'other'})).status_code,400)
    def test_queued_cancel(self):
        r=self.create();cancel_run('owner-a',r.pk);r.refresh_from_db();self.assertEqual(r.status,'cancelled');self.assertIsNone(claim_next())
    def test_uncertain_recovery(self):
        r=self.create(status='running',in_flight=True);self.assertIsNone(claim_next());r.refresh_from_db();self.assertEqual(r.status,'interrupted')
    def test_safe_recovery(self):
        r=self.create();self.assertEqual(claim_next(),r.pk);self.assertEqual(claim_next(),r.pk)
    def test_completion(self):
        r=self.create();claim_next()
        decisions=iter(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}','{"action":"final"}'])
        drive(r.pk,lambda *a,**kw:Controller(*a,**kw,model=lambda s,p: next(decisions) if p=='planning' else '4'))
        r.refresh_from_db();self.assertEqual(r.status,'completed');self.assertEqual(r.answer,'4');self.assertEqual(r.checkpoint,{})
        self.assertEqual(sum(e.payload.get('node')=='advanced_tool' for e in r.events.all()),1)
        cancel_run('owner-a',r.pk);r.refresh_from_db();self.assertEqual(r.status,'completed')
    def test_cancel_during_model(self):
        r=self.create();claim_next()
        def model(s,p): cancel_run('owner-a',r.pk);return '{"action":"final"}'
        drive(r.pk,lambda *a,**kw:Controller(*a,**kw,model=model));r.refresh_from_db();self.assertEqual(r.status,'cancelled')
    def test_delete(self):
        r=self.create();self.assertEqual(run_detail(self.req('delete'),r.pk).status_code,409)
        cancel_run('owner-a',r.pk);self.assertEqual(run_detail(self.req('delete'),r.pk).status_code,204);self.assertFalse(AgentRun.objects.filter(pk=r.pk).exists())
