from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from .configurable_test import example
from .tool_workflow import compile_definition_four, approval_target
from .execution_contracts import canonical_definition, execution_selection, requires_binding
from .governed_tools import validate_call, execute, record, verify_results
from types import SimpleNamespace


def definition_four(engine='langchain', transport='native', names=('calculator',), evaluate=True):
    spec=example(engine=engine,approval=True,evaluate=evaluate)
    spec['schema']=4
    approval=spec['steps'][1]['id']+'.approval'
    rows=[]
    for i,name in enumerate(names):
        inputs={'approval':approval}
        if name!='calculator': inputs['document_ids']='workflow.document_ids'
        if name=='knowledge_search': inputs['question']='workflow.question'
        rows.append(dict(id='tool_'+str(i),type='tool',tool=name,transport=transport if name=='calculator' else 'native',arguments={'expression':'120 * 25'} if name=='calculator' else {},inputs=inputs))
    spec['steps'][2:2]=rows
    return spec


class GovernedToolTests(TestCase):
    def test_four_frameworks(self):
        for engine in ('custom','langchain','llamaindex','langgraph'):
            spec=definition_four(engine,names=('calculator','knowledge_search','document_metadata'))
            self.assertEqual(canonical_definition(spec),spec)
            self.assertTrue(requires_binding(spec))
            self.assertEqual(execution_selection(spec)['engine'],engine)
    def test_legacy_unchanged(self):
        self.assertEqual(canonical_definition(example()),example())
    def test_unknown_tool(self):
        with self.assertRaises(ValueError): validate_call('shell','native',{})
    def test_injected_scope(self):
        with self.assertRaises(ValueError): validate_call('knowledge_search','native',{'document_ids':[1]})
    def test_mcp_scope_denied(self):
        with self.assertRaises(ValueError): validate_call('knowledge_search','mcp',{})
    def test_unsafe_expression(self):
        for exp in ('2**8','__import__("os")','True','(2+'):
            with self.assertRaises((ValueError,ArithmeticError)): validate_call('calculator','native',{'expression':exp})
    def test_budget(self):
        with self.assertRaises(ValueError): compile_definition_four(definition_four(names=('calculator',)*4))
    def test_wrong_reference(self):
        spec=definition_four(); spec['steps'][2]['inputs']['approval']='workflow.question'
        with self.assertRaises(ValueError): compile_definition_four(spec)
    def test_approval_target_changes_with_arguments(self):
        spec=definition_four(); other=deepcopy(spec); other['steps'][2]['arguments']['expression']='2+2'
        self.assertNotEqual(approval_target(spec),approval_target(other))
    def test_native_calculator(self):
        row=definition_four()['steps'][2]
        with patch('enterprise_workflows.governed_tools.scope',return_value={'document_ids':[1],'question':'Test'}):
            self.assertEqual(execute(row,'owner',{},cancelled=lambda:False),'3000')
    def test_cancellation_before_dispatch(self):
        row=definition_four()['steps'][2]
        with patch('enterprise_workflows.governed_tools.scope',return_value={}), patch('ai_frameworks.langgraph_agent.tools.calculate',return_value='3000') as calc:
            with self.assertRaises(ValueError): execute(row,'owner',{},cancelled=lambda:True)
            calc.assert_not_called()
    def test_mcp_calculator_real(self):
        row=definition_four(transport='mcp')['steps'][2]
        with patch('enterprise_workflows.governed_tools.scope',return_value={'document_ids':[1],'question':'Test'}):
            self.assertEqual(execute(row,'owner',{},cancelled=lambda:False),'3000')
    def test_tool_result_tamper(self):
        spec=definition_four(); run=SimpleNamespace(pk='synthetic',owner_sub='owner',inputs={'question':'Test','document_ids':[1]},definition=spec,cursor=3,approval_binding={'binding_digest':'a'*64})
        run.tool_results=[record(run,spec['steps'][2],'3000')]
        with patch('enterprise_workflows.governed_tools.scope',return_value=run.inputs):
            self.assertTrue(verify_results(run))
            run.tool_results[0]['output']='3001'
            with self.assertRaises(ValueError): verify_results(run)
