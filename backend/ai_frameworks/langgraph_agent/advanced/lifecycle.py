"""Sequential, request-local lifecycle helpers; no I/O or provider cancellation."""
from .state import AdvancedAgentState

TERMINAL = frozenset({'completed', 'failed', 'cancelled'})
VALID = TERMINAL | {'pending', 'running'}
ERROR_CODES = frozenset({'execution_error', 'provider_error', 'tool_error', 'iteration_limit', 'tool_limit', 'model_limit', 'invalid_state', 'retrieval_evidence_changed'})


def _status(state: AdvancedAgentState) -> str:
    status = state['status']
    if not isinstance(status, str) or status not in VALID:
        raise ValueError('Invalid execution status.')
    return status


def start_run(state: AdvancedAgentState) -> None:
    if _status(state) != 'pending' or state['cancel_requested']:
        raise ValueError('Only a non-cancelled pending run can start.')
    state['status'] = 'running'


def request_cancel(state: AdvancedAgentState) -> bool:
    """Return whether a cancellation request was newly accepted."""
    status = _status(state)
    if status in TERMINAL or state['cancel_requested']:
        return False
    state['cancel_requested'] = True
    if status == 'pending':
        acknowledge_cancel(state)
    return True


def acknowledge_cancel(state: AdvancedAgentState) -> None:
    """Call only at a safe boundary, after any in-flight operation settles."""
    if _status(state) not in {'pending', 'running'} or not state['cancel_requested']:
        raise ValueError('No active cancellation request.')
    if state['pending_tool_call'] is not None:
        raise ValueError('Resolve the pending tool call first.')
    state.update(status='cancelled', termination_reason='cancelled', final_answer='', error_code=None)


def complete_run(state: AdvancedAgentState, answer: str) -> None:
    if _status(state) != 'running':
        raise ValueError('Only a running execution can complete.')
    if state['pending_tool_call'] is not None:
        raise ValueError('Resolve the pending tool call first.')
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError('A nonempty final answer is required.')
    # The caller decides whether completion or cancellation won at the safe boundary.
    state.update(status='completed', termination_reason='completed', final_answer=answer.strip(), error_code=None)


def fail_run(state: AdvancedAgentState, error_code: str) -> None:
    if _status(state) != 'running':
        raise ValueError('Only a running execution can fail.')
    if not isinstance(error_code, str) or error_code not in ERROR_CODES:
        raise ValueError('Unsupported error code.')
    if state['pending_tool_call'] is not None:
        raise ValueError('Resolve the pending tool call first.')
    state.update(status='failed', termination_reason=error_code, final_answer='', error_code=error_code)
