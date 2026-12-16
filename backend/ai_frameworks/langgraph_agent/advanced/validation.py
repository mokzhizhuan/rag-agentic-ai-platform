"""Validate private, settled or intermediate advanced state at trusted boundaries.
No authorization, persistence, or tool argument semantic validation is performed.
"""
from uuid import UUID
from .state import AdvancedAgentState, ToolCall, ToolResult
from .lifecycle import VALID, TERMINAL, ERROR_CODES
from .limits import _CAPS, _COUNTERS


class InvalidAgentState(ValueError):
    pass


def _require(condition, field):
    if not condition:
        raise InvalidAgentState(f'Invalid agent state: {field}.')


def _text(value, maximum=None):
    return (isinstance(value, str) and bool(value.strip())
            and value == value.strip() and (maximum is None or len(value) <= maximum))


def _record(value, schema):
    return isinstance(value, dict) and set(value) == set(schema.__annotations__)


def validate_state(state: AdvancedAgentState) -> None:
    """Reject inconsistent state without mutation or disclosure of private values."""
    _require(_record(state, AdvancedAgentState), 'schema keys')
    _require(type(state['schema_version']) is int and state['schema_version'] == 1, 'schema_version')
    run_id = state['run_id']
    try:
        parsed = UUID(run_id) if isinstance(run_id, str) else None
        valid_id = parsed is not None and parsed.version == 4 and str(parsed) == run_id
    except (ValueError, AttributeError):
        valid_id = False
    _require(valid_id, 'run_id')
    _require(_text(state['owner_sub'], 120), 'owner_sub')
    cid = state['conversation_id']
    _require(cid is None or (type(cid) is int and cid > 0), 'conversation_id')
    _require(_text(state['objective'], 1500) and len(state['objective']) >= 2, 'objective')
    _require(state['provider'] in ('ollama', 'openai'), 'provider')
    status = state['status']
    _require(isinstance(status, str) and status in VALID, 'status')
    _require(type(state['cancel_requested']) is bool, 'cancel_requested')
    limits = state['limits']
    _require(isinstance(limits, dict) and set(limits) == set(_CAPS), 'limits')
    for key, cap in _CAPS.items():
        limit, count = limits[key], state[_COUNTERS[key]]
        _require(type(limit) is int and 1 <= limit <= cap, key)
        _require(type(count) is int and 0 <= count <= limit, _COUNTERS[key])
    history, pending = state['tool_history'], state['pending_tool_call']
    _require(isinstance(history, list), 'tool_history')
    _require(len(history) + int(pending is not None) <= state['tool_call_count'], 'tool accounting')
    ids = set()
    for result in history:
        _require(_record(result, ToolResult), 'tool result schema')
        _require(_text(result['call_id'], 120) and _text(result['name'], 120), 'tool result identity')
        _require(result['call_id'] not in ids, 'duplicate tool call')
        _require(result['status'] in ('success', 'error'), 'tool result status')
        ids.add(result['call_id'])
    if pending is not None:
        _require(_record(pending, ToolCall), 'pending tool schema')
        _require(_text(pending['call_id'], 120) and _text(pending['name'], 120), 'pending tool identity')
        _require(pending['call_id'] not in ids, 'duplicate pending tool')
        _require(isinstance(pending['arguments'], dict) and all(isinstance(k, str) for k in pending['arguments']), 'tool arguments')
    _require(isinstance(state['retrieved_evidence'], list) and all(isinstance(x, dict) for x in state['retrieved_evidence']), 'retrieved_evidence')
    _require(isinstance(state['execution_path'], list) and all(_text(x, 120) for x in state['execution_path']), 'execution_path')
    answer, reason, error = state['final_answer'], state['termination_reason'], state['error_code']
    _require(isinstance(answer, str), 'final_answer')
    if status in TERMINAL:
        _require(pending is None, 'terminal pending tool')
    if status == 'completed':
        _require(_text(answer) and reason == 'completed' and error is None, 'completed outcome')
    elif status == 'failed':
        _require(answer == '' and isinstance(error, str) and error in ERROR_CODES and reason == error, 'failed outcome')
    elif status == 'cancelled':
        _require(answer == '' and reason == 'cancelled' and error is None and state['cancel_requested'], 'cancelled outcome')
    else:
        _require(answer == '' and reason is None and error is None, 'active outcome')
    if status == 'pending':
        _require(not state['cancel_requested'] and pending is None and not history and not state['retrieved_evidence'] and not state['execution_path'] and all(state[k] == 0 for k in _COUNTERS.values()), 'pending execution')
