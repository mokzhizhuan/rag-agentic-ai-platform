"""Docker acceptance: real DRF, graph, calculator, PostgreSQL, synthetic planner."""
import json
from unittest.mock import patch
from django.test import TransactionTestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIRequestFactory, force_authenticate
from chat.models import Conversation
from chat.views import ask_stream
from ai_frameworks.observability.models import Execution
from .admission import locked_advanced_run, AdvancedBusy
from .controller import Controller
from .graph import run_advanced
from core.test_people import people, signed_in

BASE='ai_frameworks.langgraph_agent.advanced'

@people()
class AdvancedApiTests(TransactionTestCase):
    def setUp(self):
        self.factory=APIRequestFactory()
        self.user=signed_in('owner-a')
    def request(self, authenticated=True, **fields):
        data=dict(question='Calculate 2+2 then multiply by 3',provider='ollama',engine='langgraph',mode='advanced')
        data.update(fields)
        req=self.factory.post('/api/chat/ask-stream/',data,format='multipart')
        if authenticated: force_authenticate(req,user=self.user)
        return ask_stream(req)
    def frames(self,response):
        try: raw=b''.join(response.streaming_content).decode('utf-8')
        finally: response.close()
        return [(frame.splitlines()[0][7:],json.loads(frame.splitlines()[1][6:])) for frame in raw.split('\n\n') if frame]
    def test_anonymous(self):
        self.assertIn(self.request(authenticated=False).status_code,(401,403))
    def test_other_engine(self):
        self.assertEqual(self.request(engine='custom').status_code,400)
    def test_other_owner(self):
        c=Conversation.objects.create(owner_sub='owner-b',title='Other')
        self.assertEqual(self.request(conversation_id=c.pk).status_code,404)
    def test_extra_identity(self):
        self.assertEqual(self.request(owner_sub='owner-b').status_code,400)
    def test_attachment(self):
        self.assertEqual(self.request(files=SimpleUploadedFile('test.txt',b'private')).status_code,400)
    def test_global_admission(self):
        with locked_advanced_run():
            with self.assertRaises(AdvancedBusy):
                with locked_advanced_run(): pass
        with locked_advanced_run(): pass
    @patch(BASE+'.controller.model_text')
    def test_real_calculator_and_stream(self,model):
        model.side_effect=['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}','{"action":"tool","name":"calculator","arguments":{"expression":"4*3"}}','{"action":"final"}','The result is 12.']
        events=self.frames(self.request());self.assertEqual(events[-1][0],'done')
        self.assertEqual(events[-1][1]['assistant_message']['content'],'The result is 12.')
        self.assertEqual([p['node'] for e,p in events if e=='graph_node'].count('advanced_tool'),2)
        self.assertEqual(Conversation.objects.get(owner_sub='owner-a').messages.count(),2)
        row=Execution.objects.get(owner_sub='owner-a'); self.assertEqual(row.metadata['status'],'success');self.assertEqual(row.metadata['agent_tool_calls'],2);self.assertEqual(row.metadata['agent_model_calls'],4)
        self.assertNotIn('Calculate 2+2',repr(row.metadata));self.assertIn('advanced_observe',row.nodes)
    @patch(BASE+'.controller.model_text',return_value='invalid JSON')
    def test_failed_run_not_saved(self,model):
        events=self.frames(self.request()); self.assertEqual(events[-1][0],'error');self.assertFalse(Conversation.objects.exists())
        self.assertEqual(Execution.objects.get(owner_sub='owner-a').metadata['status'],'error')
    def test_real_graph_calculator_results(self):
        decisions=iter(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}','{"action":"tool","name":"calculator","arguments":{"expression":"4*3"}}','{"action":"final"}'])
        s=run_advanced(Controller(self.user,model=lambda s,p:next(decisions) if p=='planning' else '12'),'Calculate 2+2 then multiply by 3')
        self.assertEqual([r['output'] for r in s['tool_history']],['4','12'])

    def test_security_credential_objective_rejected_before_stream(self):
        secret='sk-proj-'+'x'*40
        response=self.request(question='Use this credential '+secret)
        self.assertEqual(response.status_code,400)
        self.assertNotIn(secret,repr(response.data))
        self.assertFalse(Conversation.objects.exists())
