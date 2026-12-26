from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4
from unittest import TestCase
from unittest.mock import Mock, patch
from ..mcp_local.protocol import MCPError
from .engine import Team, initial, validate, MultiError, ABSTAIN, ROLES, MAX_MODELS

USER=SimpleNamespace(is_authenticated=True,sub='owner-a', roles=['rag-user'])
PASSAGE=dict(document_id=1,chunk_index=0,page=None,similarity=.9,filename='synthetic.txt',text='Unit cost is 120.')

def accept_synthetic_evidence(test):
    """Unit passages have no database rows. Real scope checks run in mcp_local.integration_test."""
    scope=patch('ai_frameworks.langgraph_agent.mcp_local.client.verify_scope')
    test.scope=scope.start();test.addCleanup(scope.stop)


class MultiTests(TestCase):
    def setUp(self):accept_synthetic_evidence(self)
    def test_unauthorized_evidence_stops_before_answer(self):
        self.scope.side_effect=MCPError('mcp_scope_error')
        s=self.make(['{"role":"knowledge","task":"Find cost"}','{"question":"cost"}'],objective='Find the cost for a report',tool=lambda *_:[PASSAGE]);self.run_team(s)
        self.assertEqual((s['status'],s['error'],s['answer'],s['evidence']),('failed','verification_missing_evidence','',[]));self.scope.assert_called_with([PASSAGE],'owner-a')
    def make(self, outputs, objective='Calculate 2+2 for a report', tool=None, cancelled=lambda:False):
        self.model=Mock(side_effect=outputs);self.tool=Mock(side_effect=tool or (lambda n,a,o:'4'))
        self.id=uuid4();self.team=Team(USER,self.id,objective,model=self.model,tool=self.tool,cancelled=cancelled)
        return initial(USER,objective,self.id)
    def run_team(self,s):
        node='supervisor';self.path=[]
        for _ in range(20):
            self.path.append(node);node=self.team.step(s,node)
            if node=='end':return s
        self.fail('Unbounded execution')
    def test_calculator(self):
        s=self.make(['{"role":"calculation","task":"2+2"}','{"expression":"2+2"}','{"role":"finish","task":""}','The answer is 4.','{"verdict":"accept"}']);self.run_team(s)
        self.assertEqual((s['status'],s['answer'],s['model_calls'],s['tool_calls']),('completed','The answer is 4.',5,1));self.tool.assert_called_once_with('calculator',{'expression':'2+2'},'owner-a')
    def test_knowledge_calculation_handoff(self):
        def tool(n,a,o):return [PASSAGE] if n=='knowledge_search' else '3000'
        s=self.make(['{"question":"unit cost"}','{"expression":"120*25"}','Total is 3000 [1].','{"verdict":"accept"}'],objective='Search my knowledge base for unit cost and calculate 25 units',tool=tool);self.run_team(s)
        self.assertEqual(s['status'],'completed');self.assertEqual(s['answer'],'Total is 3000 [1].');self.assertEqual([t['role'] for t in s['tasks']],['knowledge','calculation']);self.assertIn('Unit cost is 120.',str(self.model.call_args_list[1]));self.assertEqual(s['tool_calls'],2)
    def test_general_no_tools(self):
        s=self.make(['{"role":"general","task":"Explain Python"}','Python is a language.','{"role":"finish","task":""}','Python is a language.','{"verdict":"accept"}'],objective='Explain Python');self.run_team(s);self.assertEqual(s['status'],'completed');self.tool.assert_not_called()
    def test_no_evidence(self):
        s=self.make(['{"role":"knowledge","task":"Find code"}','{"question":"code"}','{"role":"finish","task":""}'],objective='Search my knowledge base for code',tool=lambda *_:[]);self.run_team(s);self.assertEqual(s['answer'],ABSTAIN);self.assertEqual(s['model_calls'],3)
    def test_explicit_documents_without_search(self):
        s=self.make(['{"role":"finish","task":""}'],objective='Search my documents for code');self.run_team(s);self.assertEqual(s['error'],'verification_missing_task');self.tool.assert_not_called()
    def test_unknown_role(self):
        s=self.make(['{"role":"shell","task":"execute"}']);self.run_team(s);self.assertEqual(s['error'],'invalid_decision');self.tool.assert_not_called()
    def test_supervisor_owner_injection(self):
        s=self.make(['{"role":"calculation","task":"2+2","owner_sub":"owner-b"}']);self.run_team(s);self.assertEqual(s['error'],'invalid_decision');self.tool.assert_not_called()
    def test_specialist_owner_injection(self):
        s=self.make(['{"role":"knowledge","task":"Find code"}','{"question":"code","owner_sub":"owner-b"}']);self.run_team(s);self.assertEqual(s['error'],'invalid_decision');self.tool.assert_not_called()
    def test_specialist_tool_escape(self):
        s=self.make(['{"role":"calculation","task":"2+2"}','{"question":"private"}']);self.run_team(s);self.assertEqual(s['error'],'invalid_decision');self.tool.assert_not_called()
    def test_duplicate_keys(self):
        s=self.make(['{"role":"finish","role":"calculation","task":"2+2"}']);self.run_team(s);self.assertEqual(s['error'],'invalid_decision')
    def test_invalid_verdict(self):
        s=self.make(['{"role":"finish","task":""}','A draft','{"verdict":"reject"}'],objective='Explain Python');self.run_team(s);self.assertEqual(s['error'],'verification_model_rejected');self.assertEqual(s['answer'],'')
    def test_invalid_citation(self):
        s=self.make(['{"role":"finish","task":""}','A draft [99]'],objective='Explain Python');self.run_team(s);self.assertEqual(s['error'],'verification_invalid_citation')
    def test_missing_citation(self):
        s=self.make(['{"role":"knowledge","task":"Find cost"}','{"question":"cost"}','{"role":"finish","task":""}','Cost is 120.'],objective='Find the cost for a report',tool=lambda *_:[PASSAGE]);self.run_team(s);self.assertEqual(s['error'],'verification_missing_citation')
    def test_budget_global(self):
        answers=[]
        for i in range(4):answers += ['{"role":"calculation","task":"task '+str(i)+'"}','{"expression":"2+2"}']
        s=self.make(answers+['Result: 4','{"verdict":"accept"}']);self.run_team(s);self.assertEqual((len(s['tasks']),s['model_calls'],s['tool_calls']),(4,MAX_MODELS,4));self.assertEqual(s['status'],'completed')
    def test_repeat_task(self):
        s=self.make(['{"role":"calculation","task":"2+2"}','{"expression":"2+2"}','{"role":"calculation","task":"2+2"}','4','{"verdict":"accept"}']);self.run_team(s);self.assertEqual(s['tool_calls'],1)
    def test_cancel_before_model(self):
        s=self.make([],cancelled=lambda:True);self.run_team(s);self.assertEqual(s['status'],'cancelled');self.model.assert_not_called()
    def test_cancel_after_model(self):
        flag=[False]
        def output():flag[0]=True;return '{"role":"calculation","task":"2+2"}'
        s=self.make([],cancelled=lambda:flag[0]);self.model.side_effect=lambda *_:output();self.run_team(s);self.assertEqual(s['status'],'cancelled');self.tool.assert_not_called()
    def test_tool_failure(self):
        def fail(*_):raise ValueError('private')
        s=self.make(['{"role":"calculation","task":"2+2"}','{"expression":"2/0"}'],tool=fail);self.run_team(s);self.assertEqual(s['error'],'tool_error');self.assertEqual(s['tool_calls'],1);self.assertNotIn('private',repr(s))
    def test_identity_tamper(self):
        s=self.make([]);s['owner_sub']='owner-b';self.assertRaises(MultiError,self.team.step,s,'supervisor');self.model.assert_not_called()
    def test_bad_checkpoint(self):
        s=self.make([]);s['model_calls']=True;self.assertRaises(MultiError,self.team.step,s,'supervisor')
    def test_model_context_no_owner(self):
        s=self.make(['{"role":"finish","task":""}','Answer','{"verdict":"accept"}'],objective='Explain Python');self.run_team(s);self.assertNotIn('owner-a',str(self.model.call_args_list));self.assertNotIn(str(self.id),str(self.model.call_args_list))
    def test_run_independent(self):
        s=self.make([]);other=initial(USER,'Calculate 2+2',uuid4());s['tasks'].append({'role':'general','task':'x','result':'y'});self.assertEqual(other['tasks'],[])

    def test_explicit_calculation_requires_tool(self):
        s=self.make(['{"role":"finish","task":""}']);self.run_team(s);self.assertEqual(s["error"],"verification_missing_task");self.tool.assert_not_called()

    def test_simple_calculation_no_model(self):
        s=self.make([],objective='Calculate 25 * 12 and explain the result.',tool=lambda *_:'300');self.run_team(s)
        self.assertEqual((s['status'],s['answer'],s['model_calls'],s['tool_calls']),('completed','25 * 12 = 300.',0,1));self.model.assert_not_called();self.tool.assert_called_once_with('calculator',{'expression':'25 * 12'},'owner-a')
    def test_simple_failure(self):
        def fail(*_): raise ZeroDivisionError()
        s=self.make([],objective='Calculate 10 / 0.',tool=fail);self.run_team(s);self.assertEqual(s['error'],'tool_error');self.model.assert_not_called()
    def test_simple_tampered_draft(self):
        s=self.make([],objective='Calculate 2+2');node='supervisor'
        while node!='verification': node=self.team.step(s,node)
        s['draft']='5';self.team.step(s,node);self.assertEqual(s['error'],'verification_result_mismatch')
    def test_complex_requests_not_fast_path(self):
        from .engine import simple_expression
        for q in ('Calculate 2+2 then multiply by 3','Calculate 2+2 using my documents','Explain Python','Calculate 2+2 and explain the result in French'):
            self.assertIsNone(simple_expression(q))
    def test_simple_cancel_after_tool(self):
        flag=[False]
        def tool(*_): flag[0]=True;return '4'
        s=self.make([],objective='Calculate 2+2',tool=tool,cancelled=lambda:flag[0]);self.run_team(s);self.assertEqual(s['status'],'cancelled');self.assertEqual(s['answer'],'')

    def test_dependent_arithmetic(self):
        values=iter(['300','325'])
        s=self.make([],objective='Calculate 25 * 12 first, then add 25 to the result using a separate calculation task.',tool=lambda *_:next(values));self.run_team(s)
        self.assertEqual((s['status'],s['model_calls'],s['tool_calls']),('completed',0,2))
        self.assertEqual([t['result'] for t in s['tasks']],['300','325'])
        self.assertEqual(self.tool.call_args_list[1].args,('calculator',{'expression':'(300) + 25'},'owner-a'))
        self.assertIn('325',s['answer']);self.model.assert_not_called()
    def test_dependent_failure_stops(self):
        def tool(n,a,o):
            if a['expression']=='8*2':return '16'
            raise ZeroDivisionError()
        s=self.make([],objective='Calculate 8*2 then divide by 0',tool=tool);self.run_team(s)
        self.assertEqual((s['status'],s['error'],s['tool_calls']),('failed','tool_error',2));self.assertEqual(s['answer'],'')
    def test_dependent_grammar_limits(self):
        from .engine import dependent_plan
        for q in ('Calculate 2+2 then add 3 from the result','Calculate 2+2 then add 3 using my documents','Calculate 2+2 then add 3 and explain in French'):
            self.assertIsNone(dependent_plan(q))
    def test_arithmetic_disallows_knowledge(self):
        s=self.make(['{"role":"knowledge","task":"Find arithmetic"}'],objective='Calculate 2+2 and explain in French');self.run_team(s)
        self.assertEqual(s['error'],'routing_disallowed');self.tool.assert_not_called()
    def test_document_revision(self):
        replies=['{"role":"knowledge","task":"Find cost"}','{"question":"cost"}','{"role":"finish","task":""}','Cost is 999 [1].','{"verdict":"reject"}','Cost is 120 [1].','{"verdict":"accept"}']
        s=self.make(replies,objective='Search my knowledge base for cost',tool=lambda *_:[PASSAGE]);self.run_team(s)
        self.assertEqual((s['status'],s['answer'],s['revision'],s['model_calls']),('completed','Cost is 120 [1].',1,7));self.assertEqual(s['tool_calls'],1)
    def test_document_revision_rejects_twice(self):
        replies=['{"role":"knowledge","task":"Find cost"}','{"question":"cost"}','{"role":"finish","task":""}','Cost is 999 [1].','{"verdict":"reject"}','Cost is 888 [1].','{"verdict":"reject"}']
        s=self.make(replies,objective='Search my knowledge base for cost',tool=lambda *_:[PASSAGE]);self.run_team(s)
        self.assertEqual((s['status'],s['error'],s['revision']),('failed','verification_model_rejected',1));self.assertEqual(s['answer'],'')
    def test_document_missing_citation_repair(self):
        replies=['{"role":"knowledge","task":"Find cost"}','{"question":"cost"}','{"role":"finish","task":""}','Cost is 120.','Cost is 120 [1].','{"verdict":"accept"}']
        s=self.make(replies,objective='Search my knowledge base for cost',tool=lambda *_:[PASSAGE]);self.run_team(s)
        self.assertEqual((s['status'],s['revision'],s['model_calls']),('completed',1,6))
    def test_malformed_verdict_diagnostic(self):
        s=self.make(['{"role":"finish","task":""}','Python is a language.','{"verdict":"maybe"}'],objective='Explain Python');self.run_team(s)
        self.assertEqual(s['error'],'verification_invalid_verdict')

    def test_mixed_empty_evidence_not_success(self):
        replies=['{"question":"cost"}']
        s=self.make(replies,objective='Search my knowledge base for cost and calculate 2+2',tool=lambda n,a,o:[] if n=='knowledge_search' else '4');self.run_team(s)
        self.assertEqual((s['status'],s['error']),('failed','verification_missing_evidence'))
    def test_document_revision_respects_budget(self):
        s=self.make([],objective='Search my knowledge base for cost');s['evidence']=[PASSAGE];s['model_calls']=9
        self.assertRaisesRegex(MultiError,'verification_model_rejected',self.team.revise_or_fail,s,'verification_model_rejected');self.assertEqual(s['revision'],0)
    def test_abstain_cannot_skip_calculation(self):
        s=self.make(['{"role":"calculation","task":"2+2"}','{"expression":"2+2"}','{"role":"finish","task":""}',ABSTAIN]);self.run_team(s)
        self.assertEqual(s['error'],'verification_missing_task')
    def test_dependency_context_is_numbered(self):
        s=self.make([],objective='Explain Python');s['tasks']=[{'role':'general','task':'first','result':'done'}]
        self.assertEqual(self.team.context(s)['settled_tasks'],[{'task_id':1,'role':'general','task':'first','result':'done'}])

    def test_mixed_independent_required_roles(self):
        objective='Search my knowledge base for the database used by Project Atlas, calculate 25 * 12, and explain both results.'
        s=self.make(['{"question":"Project Atlas database"}','PostgreSQL [1]. 25 * 12 = 300.','{"verdict":"accept"}'],objective=objective,tool=lambda n,a,o:[{**PASSAGE,'text':'Project Atlas uses PostgreSQL.'}] if n=='knowledge_search' else '300')
        self.run_team(s)
        self.assertEqual((s['status'],s['model_calls'],s['tool_calls']),('completed',3,2))
        self.assertEqual([t['role'] for t in s['tasks']],['knowledge','calculation'])
        self.assertEqual(self.tool.call_args_list[1].args,('calculator',{'expression':'25 * 12'},'owner-a'))
        self.assertNotIn('general',self.path)

    def test_mixed_dependent_required_roles(self):
        objective="Search my knowledge base for Project Atlas's equipment cost per unit, then calculate the total cost for 25 units using the retrieved price."
        s=self.make(['{"question":"Atlas equipment cost per unit"}'],objective=objective,tool=lambda n,a,o:[{**PASSAGE,'text':'Project Atlas — Equipment Inventory\nEach equipment unit costs 120 Singapore dollars.'}] if n=='knowledge_search' else '3000')
        self.run_team(s)
        self.assertEqual((s['status'],s['model_calls'],s['tool_calls']),('completed',1,2))
        self.assertIn('SGD 120 per unit [1]',s['answer'])
        self.assertEqual(self.tool.call_args_list[1].args,('calculator',{'expression':'120 * 25'},'owner-a'))
        self.assertNotIn('general',self.path)

    def test_mixed_result_revision(self):
        s=self.make(['{"question":"cost"}','{"expression":"120*25"}','Total is 999 [1].','Total is 3000 [1].','{"verdict":"accept"}'],objective='Search my knowledge base for cost and calculate 25 units',tool=lambda n,a,o:[PASSAGE] if n=='knowledge_search' else '3000')
        self.run_team(s);self.assertEqual((s['status'],s['revision'],s['tool_calls']),('completed',1,2))

    def test_mixed_result_rejected_twice(self):
        s=self.make(['{"question":"cost"}','{"expression":"120*25"}','Total is 30001 [1].','Total is 999 [1].'],objective='Search my knowledge base for cost and calculate 25 units',tool=lambda n,a,o:[PASSAGE] if n=='knowledge_search' else '3000')
        self.run_team(s);self.assertEqual((s['status'],s['error']),('failed','verification_result_mismatch'))

    def test_mixed_empty_evidence_no_calculator(self):
        s=self.make(['{"question":"cost"}'],objective='Search my knowledge base for cost and calculate 25 units',tool=lambda *_:[])
        self.run_team(s);self.assertEqual(s['error'],'verification_missing_evidence');self.tool.assert_called_once_with('knowledge_search',{'question':'cost'},'owner-a')

    def test_mixed_reject_injected_calculation_owner(self):
        s=self.make(['{"question":"cost"}','{"expression":"120*25","owner_sub":"owner-b"}'],objective='Search my knowledge base for cost and calculate 25 units',tool=lambda *_:[PASSAGE])
        self.run_team(s);self.assertEqual(s['error'],'invalid_decision');self.assertEqual(s['tool_calls'],1)

    def test_mixed_expression_no_partial_suffix(self):
        from .engine import mixed_expression
        self.assertIsNone(mixed_expression('Search my knowledge base for cost, calculate 25 * 12, and explain both results in French.'))
        self.assertIsNone(mixed_expression('Search my knowledge base for cost, calculate 25 * 12 using the retrieved price.'))

    def test_result_not_numeric_substring(self):
        from .engine import contains_result
        for draft in ('-300', '1300', '300.5', '3000'):
            self.assertFalse(contains_result(draft,'300'))
        self.assertTrue(contains_result('SGD 3,000 [1].','3000'))

    def test_grounded_unit_price_other_project_and_quantity(self):
        from .engine import unit_total_handoff
        q="Search my knowledge base for Project Orion's equipment cost per unit, then calculate the total cost for 7 units using the retrieved price."
        self.assertEqual(unit_total_handoff(q,[{**PASSAGE,'text':'Project Orion\nEach equipment unit costs 42.50 USD.'}]),'42.50 * 7')

    def test_grounded_unit_price_missing_or_wrong_project(self):
        from .engine import unit_total_handoff
        q="Search my knowledge base for Project Orion's equipment cost per unit, then calculate the total cost for 7 units using the retrieved price."
        for content in ('Project Orion\nStandard order quantity is 25 units.','Project Atlas\nEach equipment unit costs 120 SGD.','Project Orion and Project Atlas\nEach equipment unit costs 120 SGD.'):
            with self.subTest(content=content), self.assertRaisesRegex(MultiError,'verification_missing_evidence'):
                unit_total_handoff(q,[{**PASSAGE,'text':content}])

    def test_grounded_unit_price_conflict(self):
        from .engine import unit_total_handoff
        q="Search my knowledge base for Project Orion's equipment cost per unit, then calculate the total cost for 7 units using the retrieved price."
        with self.assertRaisesRegex(MultiError,'verification_ambiguous_price'):
            unit_total_handoff(q,[{**PASSAGE,'text':f'Project Orion\nEach equipment unit costs {price} SGD.'} for price in (120,150)])

    def test_grounded_unit_price_failure_no_calculator(self):
        q="Search my knowledge base for Project Orion's equipment cost per unit, then calculate the total cost for 7 units using the retrieved price."
        s=self.make(['{"question":"Orion unit price"}'],objective=q,tool=lambda *_:[PASSAGE]);self.run_team(s)
        self.assertEqual((s['status'],s['error'],s['tool_calls']),('failed','verification_missing_evidence',1))

    def test_grounded_normalized_retrieval(self):
        objective="Search my knowledge base for Project Atlas's equipment cost per unit, then calculate the total cost for 25 units using the retrieved price."
        passages=[{**PASSAGE,'document_id':9,'filename':'multi-agent-test.txt','similarity':0.8132,'text':'Project Atlas — Equipment Inventory Project Atlas uses PostgreSQL as its database. The authentication service is Keycloak. Each equipment unit costs 120 Singapore dollars. The standard order quantity is 25 units.'},{**PASSAGE,'document_id':8,'filename':'phase11-attachment-test.txt','similarity':0.5186,'text':'Project Name: Phase 11 Attachment Regression Authentication Service: Keycloak Database: PostgreSQL with pgvector Verification Code: PHASE11-ATTACHMENT-7392 This document contains synthetic test data only.'}]
        s=self.make(['{"question":"Project Atlas equipment cost per unit"}'],objective=objective,tool=lambda n,a,o:passages if n=='knowledge_search' else '3000')
        self.run_team(s)
        self.assertEqual((s['status'],s['model_calls'],s['tool_calls']),('completed',1,2))
        self.assertEqual(s['answer'],'Project Atlas equipment costs SGD 120 per unit [1]. For 25 units: 120 × 25 = SGD 3,000.00.')
        self.assertEqual(self.tool.call_args_list[1].args,('calculator',{'expression':'120 * 25'},'owner-a'))

    def test_grounded_normalized_conflict_and_incomplete_sentence(self):
        from .engine import unit_total_handoff
        q="Search my knowledge base for Project Orion's equipment cost per unit, then calculate the total cost for 7 units using the retrieved price."
        with self.assertRaisesRegex(MultiError,'verification_ambiguous_price'):
            unit_total_handoff(q,[{**PASSAGE,'text':'Project Orion. Each equipment unit costs 42 SGD. Each equipment unit costs 50 SGD.'}])
        for text in ('Project Orion. Each equipment unit costs 42 SGD before tax.','Project Orion. Not Each equipment unit costs 42 SGD.','Project Orion. Each equipment unit costs 42 SGD. Project Atlas.'):
            with self.subTest(text=text), self.assertRaisesRegex(MultiError,'verification_missing_evidence'):
                unit_total_handoff(q,[{**PASSAGE,'text':text}])


    def test_grounded_citation_second_passage(self):
        q="Search my knowledge base for Project Orion's equipment cost per unit, then calculate the total cost for 7 units using the retrieved price."
        passages=[PASSAGE,{**PASSAGE,'document_id':2,'text':'Project Orion. Each equipment unit costs 42.50 USD.'}]
        s=self.make(['{"question":"Orion price"}'],objective=q,tool=lambda n,a,o:passages if n=='knowledge_search' else '297.5')
        self.run_team(s)
        self.assertEqual((s['status'],s['model_calls']),('completed',1))
        self.assertEqual(s['answer'],'Project Orion equipment costs USD 42.50 per unit [2]. For 7 units: 42.50 × 7 = USD 297.50.')

    def test_grounded_wrong_calculator_result(self):
        q="Search my knowledge base for Project Orion's equipment cost per unit, then calculate the total cost for 7 units using the retrieved price."
        s=self.make(['{"question":"Orion price"}'],objective=q,tool=lambda n,a,o:[{**PASSAGE,'text':'Project Orion. Each equipment unit costs 42 USD.'}] if n=='knowledge_search' else '999')
        self.run_team(s)
        self.assertEqual((s['status'],s['error']),('failed','verification_result_mismatch'))

    def test_grounded_tampered_citation(self):
        q="Search my knowledge base for Project Orion's equipment cost per unit, then calculate the total cost for 7 units using the retrieved price."
        s=self.make(['{"question":"Orion price"}'],objective=q,tool=lambda n,a,o:[{**PASSAGE,'text':'Project Orion. Each equipment unit costs 42 USD.'}] if n=='knowledge_search' else '294')
        node='supervisor'
        while node!='verification':
            node=self.team.step(s,node)
            self.assertNotEqual(node,'end')
        s['draft']=s['draft'].replace('[1]','[2]')
        self.assertEqual(self.team.step(s,node),'end')
        self.assertEqual((s['status'],s['error']),('failed','verification_result_mismatch'))
