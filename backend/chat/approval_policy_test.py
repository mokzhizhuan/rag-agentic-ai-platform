from copy import deepcopy
from unittest import TestCase
from uuid import uuid4
from types import SimpleNamespace
from .approval_policy import operation_digest
from ai_frameworks.langgraph_agent.multi.engine import Team, initial

class ApprovalPolicyTests(TestCase):
    def operation(self):
        return dict(run_id=uuid4(),owner='owner-a',objective='Calculate 2+2',mode='multi',node='calculation',state={'model_calls':1,'current':{'role':'calculation'}},tool='calculator',arguments={'expression':'2+2'},transport='mcp')
    def test_digest_stable(self):
        x=self.operation(); self.assertEqual(operation_digest(**x),operation_digest(**deepcopy(x)))
    def test_digest_binds_every_field(self):
        x=self.operation(); baseline=operation_digest(**x)
        for k,v in dict(run_id=uuid4(),owner='owner-b',objective='different',mode='single',node='tool',state={'model_calls':2},tool='knowledge_search',arguments={'expression':'3+3'},transport='native').items():
            with self.subTest(field=k):
                y={**x,k:v}
                if k=='tool': y['arguments']={'question':'test'}
                self.assertNotEqual(baseline,operation_digest(**y))
    def test_unknown_tool_and_injection(self):
        x=self.operation()
        for extra in ({'tool':'shell'},{'arguments':{'expression':'2+2','owner':'owner-b'}},{'transport':'remote'}):
            with self.assertRaises(ValueError): operation_digest(**{**x,**extra})
    def test_prepare_then_execute_without_model_repeat(self):
        user=SimpleNamespace(is_authenticated=True,sub='owner-a', roles=['rag-user']); rid=uuid4(); objective='Calculate 2+2 for a report'
        responses=iter(['{"role":"calculation","task":"2+2"}','{"expression":"2+2"}']); calls=[]
        team=Team(user,rid,objective,model=lambda *_:next(responses),tool=lambda *a:calls.append(a) or '4')
        state=initial(user,objective,rid); node=team.step(state,'supervisor'); args=team.prepare_tool(state,node)
        self.assertEqual(args,{'expression':'2+2'}); self.assertEqual(calls,[]); self.assertEqual(state['tool_calls'],0); self.assertEqual(state['model_calls'],2)
        resumed=Team(user,rid,objective,model=lambda *_:self.fail('Repeated planning'),tool=lambda *a:calls.append(a) or '4')
        self.assertEqual(resumed.step(state,node,prepared=args),'supervisor'); self.assertEqual(len(calls),1); self.assertEqual(state['model_calls'],2); self.assertEqual(state['tasks'][0]['result'],'4')
