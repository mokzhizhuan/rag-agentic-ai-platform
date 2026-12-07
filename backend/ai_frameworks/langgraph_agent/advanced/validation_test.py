import copy
import unittest
from .state import create_advanced_state
from .lifecycle import start_run, complete_run, fail_run, request_cancel, acknowledge_cancel
from .limits import reserve_tool_call, reserve_iteration, reserve_model_call
from .validation import validate_state, InvalidAgentState


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.s = create_advanced_state('Test state', 'owner-a')

    def reject(self, **changes):
        s = {**self.s, **changes}
        before = copy.deepcopy(s)
        with self.assertRaises(InvalidAgentState):
            validate_state(s)
        self.assertEqual(s, before)

    def test_initial(self):
        before = copy.deepcopy(self.s)
        validate_state(self.s)
        self.assertEqual(self.s, before)

    def test_schema(self):
        self.reject(extra=True)
        del self.s['owner_sub']
        with self.assertRaises(InvalidAgentState): validate_state(self.s)
        self.reject(schema_version=True)

    def test_identity(self):
        for change in ({'run_id':'bad'}, {'run_id':None}, {'owner_sub':' '}, {'conversation_id':True}, {'conversation_id':0}, {'owner_sub':'x'*121}):
            self.reject(**change)

    def test_request(self):
        for change in ({'objective':'a'}, {'objective':None}, {'provider':[]}, {'objective':'x'*1501}): self.reject(**change)

    def test_status_flags(self):
        self.reject(status=[])
        self.reject(cancel_requested=1)
        self.reject(cancel_requested=True)

    def test_limits_counters(self):
        self.reject(limits=None)
        for v in (True,0,6): self.reject(limits={**self.s['limits'],'max_iterations':v})
        for v in (True,-1,6): self.reject(iteration_count=v)

    def test_running_reservations(self):
        start_run(self.s)
        reserve_iteration(self.s); reserve_tool_call(self.s); reserve_model_call(self.s)
        validate_state(self.s)

    def test_pending_cannot_have_progress(self):
        self.reject(iteration_count=1)
        self.reject(execution_path=['plan'])
        self.reject(retrieved_evidence=[{}])

    def test_tool_accounting(self):
        start_run(self.s)
        call = dict(call_id='c1',name='calculator',arguments={})
        self.reject(pending_tool_call=call)
        reserve_tool_call(self.s)
        self.s['pending_tool_call'] = call
        validate_state(self.s)
        self.reject(pending_tool_call={**call,'arguments':[]})
        self.reject(pending_tool_call={**call,'owner_sub':'other'})

    def test_history_duplicates(self):
        start_run(self.s)
        reserve_tool_call(self.s); reserve_tool_call(self.s)
        result = dict(call_id='c1',name='calculator',status='success',output='300')
        self.s['tool_history'] = [result]
        validate_state(self.s)
        self.reject(tool_history=[result,result])
        self.reject(tool_history=[{**result,'status':'unknown'}])
        self.reject(pending_tool_call=dict(call_id='c1',name='calculator',arguments={}))

    def test_collection_types(self):
        self.reject(tool_history={})
        self.reject(retrieved_evidence=[None])
        self.reject(execution_path=[1])

    def test_completed(self):
        start_run(self.s); request_cancel(self.s); complete_run(self.s,'Done')
        validate_state(self.s)
        self.reject(final_answer='')
        self.reject(error_code='tool_error')
        self.reject(termination_reason=None)

    def test_failed(self):
        start_run(self.s); fail_run(self.s,'tool_error')
        validate_state(self.s)
        self.reject(error_code='raw secret')
        self.reject(final_answer='partial')

    def test_cancelled(self):
        request_cancel(self.s); validate_state(self.s)
        self.reject(cancel_requested=False)
        self.reject(termination_reason='completed')
        self.s = create_advanced_state('Test state','owner-a')
        start_run(self.s); request_cancel(self.s); acknowledge_cancel(self.s); validate_state(self.s)

    def test_terminal_pending_tool(self):
        start_run(self.s); reserve_tool_call(self.s); complete_run(self.s,'Done')
        self.reject(pending_tool_call=dict(call_id='c1',name='calculator',arguments={}))

    def test_active_outcome(self):
        start_run(self.s)
        self.reject(final_answer='premature')
        self.reject(error_code='tool_error')
        self.reject(termination_reason='completed')

    def test_error_does_not_disclose_private_value(self):
        self.s['owner_sub'] = ' private-secret '
        with self.assertRaises(InvalidAgentState) as caught: validate_state(self.s)
        self.assertNotIn('private-secret',str(caught.exception))
