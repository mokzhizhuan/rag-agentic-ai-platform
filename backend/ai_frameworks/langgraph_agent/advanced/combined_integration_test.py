"""Cross-component contract tests; no provider calls or database writes."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from .state import create_advanced_state
from .lifecycle import start_run, complete_run, fail_run, request_cancel
from .limits import reserve_iteration, reserve_tool_call, reserve_model_call, BudgetExceeded
from .owner_context import create_authorized_state, require_state_owner, OwnerAccessDenied
from .cancellation import cancellation_checkpoint
from .validation import validate_state, InvalidAgentState


class CombinedIntegrationTests(TestCase):
    def setUp(self):
        self.user = SimpleNamespace(is_authenticated=True, sub="owner-a", roles=['rag-user'])
        self.lookup = lambda owner, cid: (owner, cid) == ("owner-a", 101)
        self.state = self.new_state()

    def new_state(self):
        with patch(__package__ + ".owner_context._django_owns_conversation", self.lookup):
            return create_authorized_state(self.user, "Synthetic objective", conversation_id=101)

    def boundary(self, state=None, busy=False):
        s = self.state if state is None else state
        validate_state(s)
        require_state_owner(s, self.user, conversation_id=101, owns_conversation=self.lookup)
        result = cancellation_checkpoint(s, operation_in_flight=busy)
        validate_state(s)
        return result

    def begin(self):
        validate_state(self.state)
        start_run(self.state)
        self.assertEqual(self.boundary(), "continue")

    def tool(self, call_id="call-1"):
        self.assertEqual(self.boundary(), "continue")
        reserve_tool_call(self.state)
        self.state["pending_tool_call"] = {"call_id": call_id, "name": "calculator", "arguments": {"expression": "2+2"}}
        validate_state(self.state)

    def settle(self, status="success"):
        pending = self.state["pending_tool_call"]
        self.state["tool_history"].append({"call_id": pending["call_id"], "name": pending["name"], "status": status, "output": "4" if status == "success" else None})
        self.state["pending_tool_call"] = None
        validate_state(self.state)

    def test_successful_sequence(self):
        self.begin()
        reserve_iteration(self.state)
        reserve_model_call(self.state)
        self.tool()
        self.settle()
        self.assertEqual(self.boundary(), "continue")
        reserve_model_call(self.state, purpose="final")
        complete_run(self.state, "Synthetic answer: 4")
        self.assertEqual(self.boundary(), "stopped")
        self.assertEqual((self.state["iteration_count"], self.state["tool_call_count"], self.state["model_call_count"]), (1, 1, 2))

    def test_multiple_tool_records(self):
        self.begin()
        for i in range(2):
            reserve_iteration(self.state)
            reserve_model_call(self.state)
            self.tool(str(i))
            self.settle()
        self.assertEqual(len(self.state["tool_history"]), 2)
        self.assertEqual(self.state["tool_call_count"], 2)
        validate_state(self.state)

    def test_budget_failure(self):
        self.begin()
        self.state["limits"]["max_iterations"] = 1
        reserve_iteration(self.state)
        before = deepcopy(self.state)
        with self.assertRaises(BudgetExceeded) as cm:
            reserve_iteration(self.state)
        self.assertEqual(before, self.state)
        fail_run(self.state, cm.exception.code)
        self.assertEqual(self.boundary(), "stopped")
        self.assertEqual(self.state["error_code"], "iteration_limit")

    def test_final_slot_after_planning_exhausted(self):
        self.begin()
        for _ in range(5):
            reserve_iteration(self.state)
            reserve_model_call(self.state)
        with self.assertRaises(BudgetExceeded):
            reserve_model_call(self.state)
        reserve_model_call(self.state, purpose="final")
        complete_run(self.state, "Synthetic final response")
        self.assertEqual(self.boundary(), "stopped")
        self.assertEqual(self.state["model_call_count"], 6)

    def test_failed_tool_attempt_is_retained(self):
        self.begin()
        self.tool()
        self.settle("error")
        fail_run(self.state, "tool_error")
        self.assertEqual(self.boundary(), "stopped")
        self.assertEqual(self.state["tool_call_count"], 1)
        self.assertEqual(self.state["tool_history"][0]["status"], "error")

    def test_cancel_during_tool(self):
        self.begin()
        self.tool()
        request_cancel(self.state)
        self.assertEqual(self.boundary(busy=True), "deferred")
        with self.assertRaises(ValueError):
            reserve_model_call(self.state)
        self.settle()
        self.assertEqual(self.boundary(), "stopped")
        self.assertEqual(self.state["status"], "cancelled")
        self.assertEqual(self.state["tool_call_count"], 1)

    def test_cancel_during_model(self):
        self.begin()
        reserve_model_call(self.state)
        request_cancel(self.state)
        self.assertEqual(self.boundary(busy=True), "deferred")
        self.assertEqual(self.boundary(), "stopped")
        self.assertEqual(self.state["model_call_count"], 1)

    def test_completed_result_preserved(self):
        self.begin()
        reserve_model_call(self.state, purpose="final")
        complete_run(self.state, "Synthetic answer")
        before = deepcopy(self.state)
        self.assertFalse(request_cancel(self.state))
        self.assertEqual(self.boundary(), "stopped")
        self.assertEqual(before, self.state)

    def test_owner_change_blocks_boundary(self):
        self.begin()
        self.state["owner_sub"] = "owner-b"
        validate_state(self.state)
        before = deepcopy(self.state)
        with self.assertRaises(OwnerAccessDenied):
            self.boundary()
        self.assertEqual(before, self.state)

    def test_revoked_conversation_blocks_boundary(self):
        self.begin()
        self.lookup = lambda owner, cid: False
        before = deepcopy(self.state)
        with self.assertRaises(OwnerAccessDenied):
            self.boundary()
        self.assertEqual(before, self.state)

    def test_invalid_state_blocks_boundary(self):
        self.begin()
        self.state["iteration_count"] = 999
        before = deepcopy(self.state)
        with self.assertRaises(InvalidAgentState):
            self.boundary()
        self.assertEqual(before, self.state)

    def test_runs_remain_independent(self):
        other = self.new_state()
        self.begin()
        self.tool()
        self.settle()
        request_cancel(self.state)
        self.assertEqual(self.boundary(), "stopped")
        validate_state(other)
        self.assertNotEqual(self.state["run_id"], other["run_id"])
        self.assertEqual(other["status"], "pending")
        self.assertEqual(other["tool_history"], [])
        self.assertEqual(other["tool_call_count"], 0)
