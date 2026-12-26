from uuid import uuid4
from django.test import TransactionTestCase
from rest_framework.test import APIRequestFactory,force_authenticate
from ai_frameworks.langgraph_agent.multi.engine import Team
from ai_frameworks.observability.models import Execution
from .durable_models import AgentRun
from .durable_views import runs,run_detail,run_cancel
from .durable_execution import claim_next,cancel_run,process_one
from .multi_execution import drive_multi
from unittest.mock import patch
from core.test_people import people, signed_in

@people("owner-a", "owner-b")
class MultiDurableTests(TransactionTestCase):
    def req(self,method,body=None,owner='owner-a'):
        r=getattr(APIRequestFactory(),method)('/api/chat/agent-runs/',body,format='json')
        if owner:force_authenticate(r,user=signed_in(owner))
        return r
    def create(self,**kw):
        return AgentRun.objects.create(**{**dict(owner_sub='owner-a',request_id=uuid4(),objective='Calculate 2+2 for a report',mode='multi'),**kw})
    def test_mode_and_idempotency(self):
        body=dict(objective='Calculate 2+2 for a report',request_id=str(uuid4()),mode='multi');a=runs(self.req('post',body));b=runs(self.req('post',body));self.assertEqual(a.status_code,202);self.assertEqual(a.data['mode'],'multi');self.assertEqual(a.data['id'],b.data['id']);self.assertEqual(runs(self.req('post',{**body,'mode':'single'})).status_code,409)
    def test_invalid_mode(self):
        self.assertEqual(runs(self.req('post',dict(objective='test',request_id=str(uuid4()),mode='shell'))).status_code,400)
    def test_default_single(self):
        r=runs(self.req('post',dict(objective='test',request_id=str(uuid4()))));self.assertEqual(r.data['mode'],'single')
    def test_owner_isolation(self):
        r=self.create();self.assertEqual(run_detail(self.req('get',owner='owner-b'),r.pk).status_code,404);self.assertEqual(run_cancel(self.req('post',owner='owner-b'),r.pk).status_code,404);self.assertEqual(runs(self.req('get',owner='owner-b')).data['runs'],[])
    def test_worker_dispatch(self):
        r=self.create();replies=iter(['{"role":"calculation","task":"2+2"}','{"expression":"2+2"}','{"role":"finish","task":""}','4','{"verdict":"accept"}'])
        with patch('chat.multi_execution.drive_multi',side_effect=lambda pk:drive_multi(pk,lambda *a,**kw:Team(*a,**kw,model=lambda *_:next(replies)))):self.assertTrue(process_one())
        r.refresh_from_db();self.assertEqual((r.status,r.answer,r.checkpoint),('completed','4',{}));self.assertTrue(r.events.filter(payload__node='multi_calculation').exists());self.assertEqual(Execution.objects.get(owner_sub='owner-a').metadata['multi_model_calls'],5);self.assertNotIn('checkpoint',run_detail(self.req('get'),r.pk).data)
    def test_cancel_during_model(self):
        r=self.create();claim_next()
        def model(*_):cancel_run('owner-a',r.pk);return '{"role":"finish","task":""}'
        drive_multi(r.pk,lambda *a,**kw:Team(*a,**kw,model=model));r.refresh_from_db();self.assertEqual(r.status,'cancelled');self.assertEqual(r.checkpoint,{})
    def test_interrupted_checkpoint(self):
        r=self.create(status='running',checkpoint={'version':1});self.assertIsNone(claim_next());r.refresh_from_db();self.assertEqual(r.status,'interrupted');self.assertEqual(r.checkpoint,{})
    def test_queued_cancel(self):
        r=self.create();cancel_run('owner-a',r.pk);r.refresh_from_db();self.assertEqual(r.status,'cancelled');self.assertIsNone(claim_next())
