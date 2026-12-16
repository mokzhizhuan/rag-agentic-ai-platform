"""Explicit adapter: public progress, private terminal state, no raw graph output."""
from contextlib import closing
from .admission import locked_advanced_run
from .controller import Controller
from .graph import stream_advanced, NODES
from .validation import validate_state
from ..mcp_local.protocol import public_diagnostics

def execute_advanced(user, objective, conversation_id):
    controller=Controller(user,conversation_id)
    with locked_advanced_run(), closing(stream_advanced(controller,objective,'ollama')) as events:
        yield from events

def progress_payload(event):
    node=event['node']
    if node not in NODES: raise ValueError('Invalid progress node.')
    result={'node':node,'status':'completed'}
    for key,cap in (('iteration_count',5),('tool_call_count',5),('model_call_count',6)):
        value=event[key]
        if type(value) is not int or not 0<=value<=cap: raise ValueError('Invalid progress counter.')
        result[key]=value
    if node=='advanced_tool' and event.get('tool') in ('calculator','knowledge_search') and event.get('tool_status') in ('success','error'):
        diagnostic=public_diagnostics(event)
        if event['tool_status']!='error': diagnostic.pop('tool_error_code',None)
        result.update(tool=event['tool'],tool_status=event['tool_status'],**diagnostic)
    return result

def result_metadata(state):
    validate_state(state)
    return {'agent_iterations':state['iteration_count'],'agent_tool_calls':state['tool_call_count'],
            'agent_model_calls':state['model_call_count'], 'agent_tool_errors':sum(r['status']=='error' for r in state['tool_history']),
            'retrieved_chunks':len(state['retrieved_evidence'])}
