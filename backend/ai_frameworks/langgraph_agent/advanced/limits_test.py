from unittest import TestCase
from copy import deepcopy
from .state import create_advanced_state
from .lifecycle import start_run, request_cancel, complete_run, fail_run
from .limits import BudgetExceeded, reserve_iteration, reserve_tool_call, reserve_model_call


class BudgetTests(TestCase):
    def setUp(self):
        self.state = create_advanced_state('Test objective', 'test-owner')
        start_run(self.state)

    def assert_rejected(self, fn, exception=ValueError, code=None):
        before = deepcopy(self.state)
        with self.assertRaises(exception) as caught:
            fn(self.state)
        if code is not None:
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.state, before)

    def test_iteration_limit(self):
        for _ in range(5): reserve_iteration(self.state)
        self.assertEqual(self.state['iteration_count'], 5)
        self.assert_rejected(reserve_iteration, BudgetExceeded, 'iteration_limit')

    def test_tool_limit(self):
        for _ in range(5): reserve_tool_call(self.state)
        self.assertEqual(self.state['tool_call_count'], 5)
        self.assert_rejected(reserve_tool_call, BudgetExceeded, 'tool_limit')

    def test_final_model_slot(self):
        for _ in range(5): reserve_model_call(self.state)
        self.assert_rejected(reserve_model_call, BudgetExceeded, 'model_limit')
        reserve_model_call(self.state, purpose='final')
        self.assertEqual(self.state['model_call_count'], 6)
        self.assert_rejected(lambda s: reserve_model_call(s, purpose='final'), BudgetExceeded, 'model_limit')

    def test_pending_rejected(self):
        self.state = create_advanced_state('Test objective', 'test-owner')
        self.assert_rejected(reserve_iteration)

    def test_terminal_rejected(self):
        complete_run(self.state, 'Done')
        for fn in (reserve_iteration, reserve_tool_call, reserve_model_call): self.assert_rejected(fn)

    def test_cancel_requested_rejected(self):
        request_cancel(self.state)
        for fn in (reserve_iteration, reserve_tool_call, reserve_model_call): self.assert_rejected(fn)

    def test_pending_tool_rejected(self):
        self.state['pending_tool_call'] = {'call_id':'one','name':'calculator','arguments':{}}
        self.assert_rejected(reserve_tool_call)

    def test_invalid_limits(self):
        for value in (True, 0, -1, 6, 1.5, '5'):
            with self.subTest(value=value):
                self.state['limits']['max_iterations'] = value
                self.assert_rejected(reserve_tool_call)

    def test_invalid_counters(self):
        for value in (True, -1, 6, 1.5, '0'):
            with self.subTest(value=value):
                self.state['iteration_count'] = value
                self.assert_rejected(reserve_model_call)

    def test_lower_budget(self):
        self.state['limits']['max_model_calls'] = 1
        self.assert_rejected(reserve_model_call, BudgetExceeded, 'model_limit')
        reserve_model_call(self.state, purpose='final')
        self.assertEqual(self.state['model_call_count'], 1)

    def test_invalid_purpose(self):
        self.assert_rejected(lambda s: reserve_model_call(s, purpose='unknown'))

    def test_independent_attempts_and_failure_code(self):
        other = create_advanced_state('Other objective', 'other-owner')
        reserve_iteration(self.state)
        for _ in range(5): reserve_tool_call(self.state)
        self.assertEqual(other['tool_call_count'], 0)
        self.assertEqual(self.state['model_call_count'], 0)
        with self.assertRaises(BudgetExceeded) as caught: reserve_tool_call(self.state)
        fail_run(self.state, caught.exception.code)
        self.assertEqual(self.state['status'], 'failed')
        self.assertEqual(self.state['error_code'], 'tool_limit')
