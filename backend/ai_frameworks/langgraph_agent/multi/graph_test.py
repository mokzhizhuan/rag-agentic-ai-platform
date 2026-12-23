from unittest import TestCase
from uuid import uuid4
from .engine import Team
from .engine_test import USER, accept_synthetic_evidence
from .graph import run_graph

class MultiGraphTests(TestCase):
    def setUp(self):accept_synthetic_evidence(self)
    def test_actual_graph(self):
        replies=iter(['{"role":"calculation","task":"2+2"}','{"expression":"2+2"}','{"role":"finish","task":""}','4','{"verdict":"accept"}'])
        team=Team(USER,uuid4(),'Calculate 2+2 for a report',model=lambda *_:next(replies),tool=lambda *_:'4')
        state=run_graph(team,USER);self.assertEqual((state['status'],state['answer'],state['tool_calls']),('completed','4',1))

    def test_dependent_graph(self):
        values=iter(['300','325'])
        def no_model(*_): raise AssertionError('Unexpected inference')
        team=Team(USER,uuid4(),'Calculate 25 * 12 first, then add 25 to the result using a separate calculation task.',model=no_model,tool=lambda *_:next(values))
        state=run_graph(team,USER)
        self.assertEqual((state['status'],state['model_calls'],state['tool_calls']),('completed',0,2))
        self.assertEqual(state['tasks'][1]['task'],'(300) + 25')

    def test_revision_graph(self):
        from .engine_test import PASSAGE
        replies=iter(['{"role":"knowledge","task":"Find cost"}','{"question":"cost"}','{"role":"finish","task":""}','Cost is 999 [1].','{"verdict":"reject"}','Cost is 120 [1].','{"verdict":"accept"}'])
        team=Team(USER,uuid4(),'Search my knowledge base for cost',model=lambda *_:next(replies),tool=lambda *_:[PASSAGE])
        state=run_graph(team,USER)
        self.assertEqual((state['status'],state['revision'],state['answer']),('completed',1,'Cost is 120 [1].'))

    def test_mixed_required_graph(self):
        from .engine_test import PASSAGE
        replies=iter(['{"question":"unit cost"}','{"expression":"120*25"}','Total is 3000 [1].','{"verdict":"accept"}'])
        team=Team(USER,uuid4(),'Search my knowledge base for unit cost and calculate 25 units',model=lambda *_:next(replies),tool=lambda n,a,o:[PASSAGE] if n=='knowledge_search' else '3000')
        state=run_graph(team,USER)
        self.assertEqual((state['status'],state['model_calls'],state['tool_calls']),('completed',4,2))
        self.assertEqual([t['role'] for t in state['tasks']],['knowledge','calculation'])

    def test_structured_refinement_graph(self):
        from .retrieval_test import OBJECTIVE, passage
        batches=iter([[passage('Project Atlas uses PostgreSQL as its database.')],
                      [passage('Project Atlas uses Keycloak for authentication. Each equipment unit costs 120 SGD.',2)]])
        def no_model(*_): raise AssertionError('Unexpected inference')
        team=Team(USER,uuid4(),OBJECTIVE,model=no_model,tool=lambda *_:next(batches))
        state=run_graph(team,USER)
        self.assertEqual((state['status'],state['model_calls'],state['tool_calls']),('completed',0,2))
        self.assertIn('SGD 120 [2]',state['answer'])
