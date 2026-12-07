from unittest import TestCase
from uuid import UUID
from .state import AdvancedAgentState, create_advanced_state

class AdvancedStateTests(TestCase):
    def make(self, **kwargs):
        return create_advanced_state('Calculate 8 + 2', 'owner-a', **kwargs)

    def test_schema_keys(self):
        self.assertEqual(set(self.make()), set(AdvancedAgentState.__required_keys__))

    def test_initial_lifecycle(self):
        s = self.make()
        self.assertEqual(s['schema_version'], 1)
        self.assertEqual(s['status'], 'pending')
        self.assertFalse(s['cancel_requested'])
        for k in ('termination_reason', 'pending_tool_call', 'error_code'):
            self.assertIsNone(s[k])
        self.assertEqual(s['final_answer'], '')

    def test_budgets(self):
        s = self.make()
        self.assertEqual(s['limits'], dict(max_iterations=5, max_tool_calls=5, max_model_calls=6))
        self.assertEqual([s[k] for k in ('iteration_count', 'tool_call_count', 'model_call_count')], [0,0,0])

    def test_unique_run_ids(self):
        a, b = self.make(), self.make()
        self.assertEqual(UUID(a['run_id']).version, 4)
        self.assertNotEqual(a['run_id'], b['run_id'])

    def test_mutable_state_is_independent(self):
        a, b = self.make(), self.make()
        for k in ('tool_history', 'retrieved_evidence', 'execution_path', 'limits'):
            self.assertIsNot(a[k], b[k])
        a['limits']['max_iterations'] = 1
        a['execution_path'].append('test')
        self.assertEqual(b['limits']['max_iterations'], 5)
        self.assertEqual(b['execution_path'], [])

    def test_context(self):
        s = self.make(provider='openai', conversation_id=7)
        self.assertEqual((s['owner_sub'], s['provider'], s['conversation_id']), ('owner-a','openai',7))

    def test_objective_validation(self):
        for value in (None, 12, '', 'a', 'x'*1501):
            with self.subTest(value=value), self.assertRaises(ValueError):
                create_advanced_state(value, 'owner-a')
        self.assertEqual(create_advanced_state('  ab  ', 'owner-a')['objective'], 'ab')
        self.assertEqual(len(create_advanced_state('x'*1500, 'owner-a')['objective']),1500)

    def test_owner_validation(self):
        for value in (None, 7, '', ' ', ' owner-a', 'x'*121):
            with self.subTest(value=value), self.assertRaises(ValueError):
                create_advanced_state('Test objective', value)

    def test_provider_validation(self):
        for value in ('unknown', None, [], True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.make(provider=value)

    def test_conversation_validation(self):
        self.assertIsNone(self.make()['conversation_id'])
        for value in (True, False, 0, -1, '1', 1.0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.make(conversation_id=value)
