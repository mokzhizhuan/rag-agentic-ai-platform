"""Sequential budget reservations. Reserve before dispatch; never refund attempts."""
from .state import AdvancedAgentState

_CAPS = {'max_iterations': 5, 'max_tool_calls': 5, 'max_model_calls': 6}
_COUNTERS = {'max_iterations': 'iteration_count', 'max_tool_calls': 'tool_call_count', 'max_model_calls': 'model_call_count'}
_CODES = {'max_iterations': 'iteration_limit', 'max_tool_calls': 'tool_limit', 'max_model_calls': 'model_limit'}


class BudgetExceeded(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _check(state: AdvancedAgentState) -> None:
    if state['status'] != 'running':
        raise ValueError('Only running executions may reserve work.')
    if state['cancel_requested'] is not False:
        raise ValueError('Cancellation requested or invalid cancellation flag.')
    limits = state['limits']
    if not isinstance(limits, dict) or set(limits) != set(_CAPS):
        raise ValueError('Invalid execution limits.')
    for key, cap in _CAPS.items():
        limit, count = limits[key], state[_COUNTERS[key]]
        if type(limit) is not int or not 1 <= limit <= cap:
            raise ValueError('Invalid execution limit.')
        if type(count) is not int or not 0 <= count <= limit:
            raise ValueError('Invalid execution counter.')
    if state['pending_tool_call'] is not None:
        raise ValueError('Resolve the pending tool call first.')


def _reserve(state: AdvancedAgentState, key: str, *, hold_back: int = 0) -> None:
    _check(state)
    counter = _COUNTERS[key]
    if state[counter] >= state['limits'][key] - hold_back:
        raise BudgetExceeded(_CODES[key])
    state[counter] += 1


def reserve_iteration(state: AdvancedAgentState) -> None:
    _reserve(state, 'max_iterations')


def reserve_tool_call(state: AdvancedAgentState) -> None:
    _reserve(state, 'max_tool_calls')


def reserve_model_call(state: AdvancedAgentState, *, purpose: str = 'planning') -> None:
    if purpose not in ('planning', 'final'):
        raise ValueError('Invalid model call purpose.')
    # Preserve one call for final generation, including after planning retries.
    _reserve(state, 'max_model_calls', hold_back=1 if purpose == 'planning' else 0)
