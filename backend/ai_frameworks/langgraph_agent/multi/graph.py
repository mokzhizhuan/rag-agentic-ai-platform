"""Nonpersistent LangGraph adapter over the same durable node functions."""
from typing import TypedDict
from copy import deepcopy
from .engine import NODES, initial

class GraphState(TypedDict):
    team: dict
    next_node: str

def build_graph(team):
    from langgraph.graph import StateGraph, START, END
    graph=StateGraph(GraphState)
    def wrap(name):
        def step(g):
            s=deepcopy(g['team']); nxt=team.step(s,name)
            return {'team':s,'next_node':nxt}
        return step
    routes={name:name for name in NODES}; routes['end']=END
    for name in NODES:
        graph.add_node(name,wrap(name))
        graph.add_conditional_edges(name,lambda g:g['next_node'],routes)
    graph.add_edge(START,'supervisor')
    return graph.compile()

def run_graph(team,user):
    from langsmith import tracing_context
    with tracing_context(enabled=False):
        return build_graph(team).invoke({'team':initial(user,team.objective,team.run_id),'next_node':'supervisor'},config={'recursion_limit':24})['team']
