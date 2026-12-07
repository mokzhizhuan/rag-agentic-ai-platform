import unittest
from copy import deepcopy

from .state import create_advanced_state
from .lifecycle import start_run, request_cancel, complete_run, fail_run
from .limits import reserve_tool_call, reserve_model_call
from .cancellation import cancellation_checkpoint


class CancellationCheckpointTests(unittest.TestCase):
    def make_state(self):
        state = create_advanced_state("Test cancellation", "owner-a")
        start_run(state)
        return state

    def check(self, state, busy=False):
        return cancellation_checkpoint(state, operation_in_flight=busy)

    def test_running_can_continue(self):
        state = self.make_state()
        before = deepcopy(state)
        self.assertEqual(self.check(state), "continue")
        self.assertEqual(state, before)

    def test_pending_cannot_dispatch(self):
        state = create_advanced_state("Test cancellation", "owner-a")
        with self.assertRaises(ValueError):
            self.check(state)

    def test_safe_boundary_acknowledges(self):
        state = self.make_state()
        request_cancel(state)
        self.assertEqual(self.check(state), "stopped")
        self.assertEqual(state["status"], "cancelled")
        self.assertEqual(state["termination_reason"], "cancelled")

    def test_inflight_model_defers_without_refund(self):
        state = self.make_state()
        reserve_model_call(state)
        request_cancel(state)
        before = deepcopy(state)
        self.assertEqual(self.check(state, True), "deferred")
        self.assertEqual(state, before)
        self.assertEqual(self.check(state), "stopped")
        self.assertEqual(state["model_call_count"], 1)

    def test_pending_tool_defers_until_settled(self):
        state = self.make_state()
        reserve_tool_call(state)
        state["pending_tool_call"] = {"call_id": "test-1", "name": "calculator", "arguments": {}}
        request_cancel(state)
        before = deepcopy(state)
        self.assertEqual(self.check(state), "deferred")
        self.assertEqual(state, before)
        state["tool_history"].append({"call_id": "test-1", "name": "calculator", "status": "success", "output": "300"})
        state["pending_tool_call"] = None
        self.assertEqual(self.check(state), "stopped")
        self.assertEqual(state["tool_call_count"], 1)
        self.assertEqual(state["tool_history"][0]["output"], "300")

    def test_busy_without_cancellation_cannot_dispatch(self):
        state = self.make_state()
        self.assertEqual(self.check(state, True), "deferred")
        state["pending_tool_call"] = {"call_id": "test-1", "name": "calculator", "arguments": {}}
        self.assertEqual(self.check(state), "deferred")

    def test_terminal_outcomes_preserved(self):
        for finish in (lambda s: complete_run(s, "Done"), lambda s: fail_run(s, "tool_error")):
            state = self.make_state()
            request_cancel(state)
            finish(state)
            before = deepcopy(state)
            self.assertEqual(self.check(state), "stopped")
            self.assertEqual(state, before)

    def test_pending_cancel_and_repeated_checkpoint(self):
        state = create_advanced_state("Test cancellation", "owner-a")
        request_cancel(state)
        before = deepcopy(state)
        self.assertEqual(self.check(state), "stopped")
        self.assertEqual(self.check(state), "stopped")
        self.assertEqual(state, before)

    def test_invalid_flags_and_status(self):
        for field, value in (("cancel_requested", 1), ("status", "unknown"), ("status", [])):
            state = self.make_state()
            state[field] = value
            before = deepcopy(state)
            with self.assertRaises(ValueError):
                self.check(state)
            self.assertEqual(state, before)
        with self.assertRaises(ValueError):
            self.check(self.make_state(), 0)

    def test_run_isolation(self):
        a, b = self.make_state(), self.make_state()
        request_cancel(a)
        self.assertEqual(self.check(a), "stopped")
        self.assertEqual(self.check(b), "continue")
