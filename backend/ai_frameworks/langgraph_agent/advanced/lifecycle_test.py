from copy import deepcopy
from unittest import TestCase
from .state import create_advanced_state
from .lifecycle import start_run, request_cancel, acknowledge_cancel, complete_run, fail_run


class LifecycleTests(TestCase):
    def setUp(self):
        self.state = create_advanced_state('Calculate 2 + 2', 'test-owner')

    def rejected(self, fn, *args):
        before = deepcopy(self.state)
        with self.assertRaises(ValueError):
            fn(self.state, *args)
        self.assertEqual(self.state, before)

    def test_start(self):
        start_run(self.state)
        self.assertEqual(self.state['status'], 'running')

    def test_start_twice(self):
        start_run(self.state)
        self.rejected(start_run)

    def test_pending_cannot_complete_or_fail(self):
        self.rejected(complete_run, '4')
        self.rejected(fail_run, 'tool_error')

    def test_complete(self):
        start_run(self.state)
        complete_run(self.state, ' 4 ')
        self.assertEqual((self.state['status'], self.state['final_answer'], self.state['termination_reason'], self.state['error_code']), ('completed', '4', 'completed', None))

    def test_empty_answer(self):
        start_run(self.state)
        for answer in ('', ' ', None, 4):
            self.rejected(complete_run, answer)

    def test_failure(self):
        start_run(self.state)
        fail_run(self.state, 'provider_error')
        self.assertEqual((self.state['status'], self.state['termination_reason'], self.state['error_code'], self.state['final_answer']), ('failed', 'provider_error', 'provider_error', ''))

    def test_error_code_allowlist(self):
        start_run(self.state)
        self.rejected(fail_run, 'raw private exception')

    def test_pending_cancel(self):
        self.assertTrue(request_cancel(self.state))
        self.assertEqual(self.state['status'], 'cancelled')
        self.assertTrue(self.state['cancel_requested'])
        self.rejected(start_run)

    def test_running_cancel(self):
        start_run(self.state)
        self.assertTrue(request_cancel(self.state))
        self.assertEqual(self.state['status'], 'running')
        self.assertFalse(request_cancel(self.state))
        acknowledge_cancel(self.state)
        self.assertEqual((self.state['status'], self.state['termination_reason']), ('cancelled', 'cancelled'))

    def test_ack_without_request(self):
        self.rejected(acknowledge_cancel)
        start_run(self.state)
        self.rejected(acknowledge_cancel)

    def test_terminal_immutable(self):
        for outcome in ('completed', 'failed', 'cancelled'):
            self.setUp()
            start_run(self.state)
            if outcome == 'completed':
                complete_run(self.state, '4')
            elif outcome == 'failed':
                fail_run(self.state, 'tool_error')
            else:
                request_cancel(self.state)
                acknowledge_cancel(self.state)
            before = deepcopy(self.state)
            self.assertFalse(request_cancel(self.state))
            self.assertEqual(self.state, before)
            self.rejected(start_run)
            self.rejected(complete_run, 'other')
            self.rejected(fail_run, 'execution_error')
            self.rejected(acknowledge_cancel)

    def test_completion_wins_before_ack(self):
        start_run(self.state)
        request_cancel(self.state)
        complete_run(self.state, '4')
        self.assertEqual(self.state['status'], 'completed')
        self.assertTrue(self.state['cancel_requested'])
        self.rejected(acknowledge_cancel)

    def test_pending_tool_blocks_terminal(self):
        start_run(self.state)
        self.state['pending_tool_call'] = {'call_id':'x', 'name':'calculator', 'arguments':{}}
        request_cancel(self.state)
        self.rejected(acknowledge_cancel)
        self.rejected(complete_run, '4')
        self.rejected(fail_run, 'tool_error')

    def test_invalid_status(self):
        self.state['status'] = 'unknown'
        self.rejected(start_run)
        self.rejected(request_cancel)
