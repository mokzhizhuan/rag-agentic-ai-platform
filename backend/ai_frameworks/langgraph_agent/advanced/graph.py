"""Experimental sequential LangGraph; no checkpointer or automatic tracing."""
from typing import TypedDict
from contextlib import closing
from copy import deepcopy
from .state import AdvancedAgentState
from .controller import Controller
from .validation import validate_state
from .lifecycle import TERMINAL
from ..mcp_local.protocol import public_diagnostics

class GraphState(TypedDict):
    agent: AdvancedAgentState
    next_node: str

NODES = ('advanced_initialize','advanced_plan','advanced_tool','advanced_observe','advanced_finalize')

def build_graph(controller: Controller):
    from langgraph.graph import StateGraph, START, END
    graph=StateGraph(GraphState)
    def init(g):
        s=deepcopy(g['agent']);controller.initialize(s)
        return {'agent':s,'next_node':'plan' if s['status']=='running' else 'end'}
    def wrap(fn):
        def node(g):
            s=deepcopy(g['agent']); n=fn(s)
            return {'agent':s,'next_node':n or 'end'}
        return node
    for name,fn in zip(NODES,(init,wrap(controller.plan),wrap(controller.execute),wrap(controller.observe),wrap(controller.final))):
        graph.add_node(name,fn)
    graph.add_edge(START,NODES[0])
    routes={'plan':NODES[1],'tool':NODES[2],'observe':NODES[3],'final':NODES[4],'end':END}
    for name in NODES[:-1]:
        graph.add_conditional_edges(name,lambda g:g['next_node'],routes)
    graph.add_edge(NODES[-1],END)
    return graph.compile()

def run_advanced(controller, objective, provider='ollama'):
    from langsmith import tracing_context
    with tracing_context(enabled=False):
        result=build_graph(controller).invoke({'agent':controller.initial(objective,provider),'next_node':'plan'},config={'recursion_limit':24})['agent']
    validate_state(result)
    if result['status'] not in TERMINAL: raise RuntimeError('Advanced execution did not terminate.')
    return result

def stream_advanced(controller, objective, provider='ollama'):
    """Internal generator. Only progress is public; result state is private."""
    updates=build_graph(controller).stream({'agent':controller.initial(objective,provider),'next_node':'plan'},config={'recursion_limit':24},stream_mode='updates')
    last=None
    from langsmith import tracing_context
    with tracing_context(enabled=False), closing(updates):
        for update in updates:
            for name,data in update.items():
                if name not in NODES: raise RuntimeError('Unexpected graph node.')
                s=data['agent'];validate_state(s);last=s
                event={'type':'progress','node':name,'status':'completed','iteration_count':s['iteration_count'], 'tool_call_count':s['tool_call_count'], 'model_call_count':s['model_call_count']}
                if name=='advanced_tool' and s['tool_history']:
                    tool=s['tool_history'][-1]
                    event.update(tool=tool['name'],tool_status=tool['status'],**public_diagnostics(getattr(controller,'tool_diagnostics',{})))
                yield event
    if last is None or last['status'] not in TERMINAL: raise RuntimeError('Advanced execution did not terminate.')
    yield {'type':'result','state':last}
