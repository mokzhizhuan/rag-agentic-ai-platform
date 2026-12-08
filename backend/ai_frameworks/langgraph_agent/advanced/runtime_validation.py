"""Strict execution-only checks, separate from the generic lifecycle schema."""
from .validation import validate_state, InvalidAgentState
from .registry import TOOLS, validate_arguments, normalize_output
from ..security import safe_text, safe_owner


def validate_runtime(state):
    validate_state(state)
    try:
        safe_text(state['objective'],1500,minimum=2)
        safe_owner(state['owner_sub'])
        pending = state['pending_tool_call']
        if state['tool_call_count'] != len(state['tool_history'])+int(pending is not None):
            raise ValueError()
        if pending is not None and validate_arguments(pending['name'],pending['arguments']) != pending['arguments']:
            raise ValueError()
        expected = []
        seen = {}
        for result in state['tool_history']:
            name, output = result['name'], result['output']
            if name not in TOOLS:
                raise ValueError()
            if result['status'] == 'error':
                if output is not None: raise ValueError()
                continue
            if normalize_output(name,output) != output:
                raise ValueError()
            if name == 'knowledge_search':
                for passage in output:
                    key = (passage['document_id'],passage['chunk_index'])
                    if key in seen:
                        if any(seen[key][k]!=passage[k] for k in ('text','filename','page')):
                            raise ValueError()
                    else:
                        seen[key] = passage
                        if len(expected)<4: expected.append(passage)
        if state['retrieved_evidence'] != expected:
            raise ValueError()
        if state['final_answer']: safe_text(state['final_answer'],4000)
    except (ValueError, TypeError, KeyError):
        raise InvalidAgentState('Invalid agent runtime state.') from None
