from unittest import TestCase
from types import SimpleNamespace
from .controller import Controller
from .graph import run_advanced,stream_advanced

class GraphTests(TestCase):
    def controller(self):
        decisions=iter(['{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}','{"action":"tool","name":"calculator","arguments":{"expression":"4*3"}}','{"action":"final"}'])
        return Controller(SimpleNamespace(is_authenticated=True,sub='test-owner', roles=['rag-user']), model=lambda s,p:next(decisions) if p=='planning' else '12',tool=lambda n,a,o:'4' if a['expression']=='2+2' else '12')
    def test_iterative_graph(self):
        s=run_advanced(self.controller(),'Calculate 2+2 then multiply by 3');self.assertEqual(s['status'],'completed');self.assertEqual(s['tool_call_count'],2);self.assertEqual(s['final_answer'],'12')
    def test_progress_and_result(self):
        events=list(stream_advanced(self.controller(),'Calculate 2+2 then multiply by 3'));self.assertEqual(events[-1]['type'],'result');self.assertEqual(events[-1]['state']['status'],'completed');self.assertEqual([e['node'] for e in events if e['type']=='progress'].count('advanced_tool'),2)
