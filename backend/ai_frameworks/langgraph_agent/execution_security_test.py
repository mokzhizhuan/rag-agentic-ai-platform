"""Focused unit regressions; no database, provider or subprocess calls."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from .execution_security import authorize_evidence, cancellation_requested, require_not_cancelled
from .advanced import registry, controller
from .multi import engine
from .mcp_local.protocol import MCPError

OWNER = 'synthetic-owner'
P = dict(document_id=1, chunk_index=0, page=None, similarity=0.8,
         text='Synthetic evidence.', filename='fixture.txt')


class ExecutionSecurityTests(unittest.TestCase):
    def test_cancel_none(self):
        self.assertFalse(cancellation_requested(None))

    def test_cancel_exact_bool(self):
        self.assertTrue(cancellation_requested(lambda: True))
        for value in (1, 0, None, 'false', []):
            with self.assertRaises(ValueError):
                cancellation_requested(lambda: value)

    def test_cancel_error_codes(self):
        for value, code in ((True, 'mcp_cancelled'), (1, 'mcp_config_error')):
            with self.assertRaises(MCPError) as cm:
                require_not_cancelled(lambda: value)
            self.assertEqual(cm.exception.code, code)

    def test_empty_evidence_no_db(self):
        with patch('ai_frameworks.langgraph_agent.mcp_local.client.verify_scope') as scope:
            authorize_evidence([], OWNER)
            scope.assert_not_called()

    def test_scope_forwarded(self):
        with patch('ai_frameworks.langgraph_agent.mcp_local.client.verify_scope') as scope:
            authorize_evidence([P], OWNER)
            scope.assert_called_once_with([P], OWNER)

    def test_scope_rejection_propagates(self):
        with patch('ai_frameworks.langgraph_agent.mcp_local.client.verify_scope', side_effect=MCPError('mcp_scope_error')):
            with self.assertRaises(MCPError):
                authorize_evidence([P], OWNER)

    def test_scope_bound(self):
        for bad in (None, {}, [P]*9):
            with self.assertRaises(ValueError):
                authorize_evidence(bad, OWNER)

    def test_duplicate_selected_evidence(self):
        for other in (P, dict(P, text='Different.')):
            with self.assertRaises(ValueError):
                registry.normalize_output('knowledge_search', [P, other])

    def test_two_passage_budget(self):
        self.assertEqual(registry.normalize_output('knowledge_search', [P, dict(P, chunk_index=1), dict(P, chunk_index=2)]), [P, dict(P, chunk_index=1)])

    def test_argument_allowlist(self):
        for name,args in [('shell',{}),('calculator',{'expression':'1+2','owner':OWNER}),('knowledge_search',{'question':'test','document_ids':[1]})]:
            with self.assertRaises(registry.InvalidDecision):
                registry.validate_arguments(name,args)

    def test_native_pre_cancel(self):
        with patch.object(registry,'configured_transport',return_value='native'), patch.object(registry,'dispatch_native') as tool:
            with self.assertRaises(MCPError):
                registry.dispatch('calculator',{'expression':'1+2'},OWNER,cancelled=lambda:True)
            tool.assert_not_called()

    def test_native_post_cancel(self):
        with patch.object(registry,'configured_transport',return_value='native'), patch.object(registry,'dispatch_native',return_value='3') as tool:
            with self.assertRaises(MCPError) as cm:
                registry.dispatch('calculator',{'expression':'1+2'},OWNER,cancelled=Mock(side_effect=[False,True]))
            self.assertEqual(cm.exception.code,'mcp_cancelled')
            tool.assert_called_once()

    def test_native_success(self):
        with patch.object(registry,'configured_transport',return_value='native'), patch.object(registry,'dispatch_native',return_value='3'):
            self.assertEqual(registry.dispatch('calculator',{'expression':'1+2'},OWNER), '3')

    def test_advanced_denies_stale_evidence_before_model(self):
        c=object.__new__(controller.Controller)
        c.context=SimpleNamespace(owner_sub=OWNER)
        c.boundary=Mock(return_value=True); c.model=Mock()
        s=dict(retrieved_evidence=[P],execution_path=[],iteration_count=0,model_call_count=0,tool_call_count=0,
               limits=dict(max_iterations=2,max_model_calls=3,max_tool_calls=2))
        with patch.object(controller,'authorize_evidence',side_effect=MCPError('mcp_scope_error')), patch.object(controller,'fail_run') as fail:
            self.assertEqual(c.plan(s),'end')
            fail.assert_called_once_with(s,'retrieval_evidence_changed'); c.model.assert_not_called()

    def test_advanced_final_denies_stale_evidence(self):
        c=object.__new__(controller.Controller)
        c.context=SimpleNamespace(owner_sub=OWNER)
        c.boundary=Mock(return_value=True); c.model=Mock()
        s=dict(retrieved_evidence=[P],execution_path=[],tool_history=[dict(name='knowledge_search',status='success')],objective='my documents')
        with patch.object(controller,'authorize_evidence',side_effect=MCPError('mcp_scope_error')), patch.object(controller,'fail_run') as fail:
            c.final(s); fail.assert_called_once_with(s,'retrieval_evidence_changed'); c.model.assert_not_called()

    def test_advanced_discards_cancelled_tool_output(self):
        c=object.__new__(controller.Controller)
        c.context=SimpleNamespace(owner_sub=OWNER); c.user=object(); c.cid=None; c.lookup=Mock()
        c.tool_diagnostics={}; c.cancelled=Mock(side_effect=[False,True,True]); c.tool=Mock(return_value='3')
        s=dict(owner_sub=OWNER,status='running',pending_tool_call=dict(call_id='one',name='calculator',arguments={'expression':'1+2'}),execution_path=[],cancel_requested=False,tool_history=[],retrieved_evidence=[])
        def cancel(state): state['cancel_requested']=True
        with patch.object(controller,'validate_runtime'), patch.object(controller,'validate_state'), patch.object(controller,'require_state_owner'), patch.object(controller,'request_cancel',side_effect=cancel):
            self.assertEqual(c.execute(s),'observe')
        self.assertIsNone(s['pending_tool_call'])
        self.assertEqual(s['tool_history'],[dict(call_id='one',name='calculator',status='error',output=None)])
        c.tool.assert_called_once()

    def test_advanced_final_rechecks_after_model(self):
        c=object.__new__(controller.Controller)
        c.context=SimpleNamespace(owner_sub=OWNER); c.boundary=Mock(return_value=True); c.model=Mock(return_value='Synthetic evidence. [1]')
        s=dict(retrieved_evidence=[P],execution_path=[],tool_history=[dict(name='knowledge_search',status='success')],objective='my documents')
        with patch.object(controller,'authorize_evidence',side_effect=[None,MCPError('mcp_scope_error')]), patch.object(controller,'reserve_model_call'), patch.object(controller,'fail_run') as fail, patch.object(controller,'complete_run') as complete:
            c.final(s); fail.assert_called_once_with(s,'retrieval_evidence_changed'); complete.assert_not_called(); c.model.assert_called_once()

    def team(self, objective='Calculate 1+2'):
        team=object.__new__(engine.Team)
        team.owner=OWNER; team.objective=objective; team.run_id='00000000-0000-4000-8000-000000000001'
        team.model=Mock(); team.tool=Mock(return_value='3'); team.cancelled=lambda:False; team.tool_diagnostics={}
        s=dict(version=2,owner_sub=OWNER,run_id=team.run_id,objective=objective,tasks=[],current=None,evidence=[],model_calls=0,tool_calls=0,draft='',answer='',status='running',error='',revision=0)
        return team,s

    def test_multi_invalid_cancellation(self):
        t,s=self.team(); t.cancelled=lambda:1
        with self.assertRaises(engine.MultiError): t.check(s)

    def test_multi_scope_denial_before_model(self):
        t,s=self.team('Explain the evidence'); s['evidence']=[P]
        with patch.object(engine,'authorize_evidence',side_effect=MCPError('mcp_scope_error')):
            with self.assertRaises(engine.MultiError): t.ask(s,'test',{})
            t.model.assert_not_called(); self.assertEqual(s['model_calls'],0)

    def test_multi_prepared_arithmetic_mismatch(self):
        t,s=self.team(); self.assertEqual(t.step(s,'supervisor'),'calculation')
        self.assertEqual(t.step(s,'calculation',prepared={'expression':'2+2'}),'end')
        self.assertEqual(s['error'],'invalid_state'); t.tool.assert_not_called()

    def test_multi_prepared_arithmetic_success(self):
        t,s=self.team(); t.step(s,'supervisor')
        self.assertEqual(t.step(s,'calculation',prepared={'expression':'1+2'}),'supervisor')
        t.tool.assert_called_once_with('calculator',{'expression':'1+2'},OWNER)

    def test_multi_dependent_arithmetic_mismatch(self):
        t,s=self.team('Calculate 1+2, then add 4 to the result')
        t.step(s,'supervisor'); t.step(s,'calculation',prepared={'expression':'1+2'}); t.step(s,'supervisor')
        self.assertEqual(t.step(s,'calculation',prepared={'expression':'3+5'}),'end')
        self.assertEqual(s['error'],'invalid_state'); self.assertEqual(t.tool.call_count,1)

    def test_multi_malformed_prepared_arguments(self):
        t,s=self.team(); t.step(s,'supervisor')
        self.assertEqual(t.step(s,'calculation',prepared={'expression':'1+2','owner':OWNER}),'end')
        self.assertEqual(s['error'],'invalid_decision'); t.tool.assert_not_called()

    def test_multi_cancellation_during_tool(self):
        t,s=self.team(); t.step(s,'supervisor'); cancelled=[False]
        t.cancelled=lambda:cancelled[0]
        def tool(*args):
            cancelled[0]=True
            return '3'
        t.tool=Mock(side_effect=tool)
        self.assertEqual(t.step(s,'calculation',prepared={'expression':'1+2'}),'end')
        self.assertEqual(s['status'],'cancelled'); self.assertEqual(s['tasks'],[])

    def test_multi_scope_failure_before_publication(self):
        t,s=self.team('Explain facts'); s['evidence']=[P]
        def complete(state,*args,**kwargs):
            state.update(status='completed',answer='Synthetic evidence. [1]')
            return 'end'
        t._step=Mock(side_effect=complete)
        with patch.object(engine,'authorize_evidence',side_effect=[None,MCPError('mcp_scope_error')]):
            self.assertEqual(t.step(s,'verification'),'end')
        self.assertEqual(s['status'],'failed'); self.assertEqual(s['answer'],'')

    def test_multi_evidence_price_prepared_mismatch(self):
        objective="Search my knowledge base for Project Bluebird's equipment cost per unit, then calculate the total cost for 3 units using the retrieved price."
        t,s=self.team(objective)
        s['tasks']=[dict(role='knowledge',task='Retrieve the document facts requested in the objective.',result='Retrieved evidence')]
        s['tool_calls']=1
        s['evidence']=[dict(P,text='Project Bluebird. Each equipment unit costs 10 SGD.')]
        with patch.object(engine,'authorize_evidence'):
            self.assertEqual(t.step(s,'supervisor'),'calculation')
            self.assertEqual(t.step(s,'calculation',prepared={'expression':'20 * 3'}),'end')
        self.assertEqual(s['error'],'invalid_state'); t.tool.assert_not_called()


if __name__=='__main__':
    unittest.main()
