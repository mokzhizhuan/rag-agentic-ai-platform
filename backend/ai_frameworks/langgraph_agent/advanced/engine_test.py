from unittest import TestCase
from types import SimpleNamespace
from .controller import Controller
from .planner import parse_decision
from .registry import InvalidDecision, normalize_output

class EngineTests(TestCase):
    def make(self, decisions, tool=None, cancelled=None):
        self.calls=[]; self.decisions=iter(decisions)
        def model(s,purpose):
            self.calls.append(purpose)
            return next(self.decisions) if purpose=='planning' else 'Final answer.'
        self.c=Controller(SimpleNamespace(is_authenticated=True,sub='owner-a', roles=['rag-user']), model=model,
                          tool=tool or (lambda n,a,o:'4'),cancelled=cancelled)
        return self.c.initial('Calculate 2+2')
    def drive(self,s):
        self.c.initialize(s)
        while s['status']=='running':
            next_node=self.c.plan(s)
            if next_node=='final': self.c.final(s);break
            if next_node=='tool':
                self.c.execute(s); self.c.observe(s)
            else: break
        return s
    def test_two_tools(self):
        s=self.make(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}']*2+['{"action":"final"}'])
        self.drive(s); self.assertEqual(s['status'],'completed'); self.assertEqual(s['tool_call_count'],2);self.assertEqual(s['model_call_count'],4)
    def test_budget(self):
        s=self.make(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}']*5)
        self.drive(s);self.assertEqual((s['iteration_count'],s['tool_call_count'],s['model_call_count']),(5,5,6))
    def test_invalid_decision(self):
        s=self.make(['not JSON']);self.drive(s);self.assertEqual(s['status'],'failed');self.assertEqual(s['tool_call_count'],0)
    def test_unknown_tool(self):
        with self.assertRaises(InvalidDecision):parse_decision('{"action":"tool","name":"shell","arguments":{}}')
    def test_injected_owner(self):
        with self.assertRaises(InvalidDecision):parse_decision('{"action":"tool","name":"knowledge_search","arguments":{"question":"test","owner_sub":"owner-b"}}')
    def test_duplicate_key(self):
        with self.assertRaises(InvalidDecision):parse_decision('{"action":"final","action":"tool"}')
    def test_no_evidence(self):
        s=self.make(['{"action":"tool","name":"knowledge_search","arguments":{"question":"test"}}','{"action":"final"}'],tool=lambda n,a,o:[])
        self.drive(s);self.assertIn('could not find',s['final_answer']);self.assertEqual(s['model_call_count'],2)
    def test_cancel_before_start(self):
        s=self.make([],cancelled=lambda:True);self.drive(s);self.assertEqual(s['status'],'cancelled');self.assertEqual(self.calls,[])
    def test_tool_failure_counts(self):
        def fail(*args):raise RuntimeError('secret')
        s=self.make(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}','{"action":"final"}'],tool=fail)
        self.drive(s);self.assertEqual(s['tool_history'][0]['status'],'error');self.assertIsNone(s['tool_history'][0]['output']);self.assertEqual(s['tool_call_count'],1)
    def test_owner_bound(self):
        seen=[]
        s=self.make(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}','{"action":"final"}'],tool=lambda n,a,o:seen.append(o) or '4')
        self.drive(s);self.assertEqual(seen,['owner-a'])
    def test_cancel_after_tool(self):
        flag=[False]
        def tool(*args):flag[0]=True;return '4'
        s=self.make(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}'],tool=tool,cancelled=lambda:flag[0]);self.drive(s);self.assertEqual(s['status'],'cancelled');self.assertEqual(s['tool_call_count'],1)
    def test_output_validation(self):
        with self.assertRaises(ValueError):normalize_output('knowledge_search',[{'document_id':True}])
