"""Durable node driver. Existing worker owns the shared PostgreSQL admission lock.
On worker loss, any started multi-agent checkpoint is interrupted, not replayed.
"""
from copy import deepcopy
from types import SimpleNamespace
from django.db import transaction
from ai_frameworks.langgraph_agent.multi.engine import Team, initial, validate, NODES, ROLES, MAX_TASKS, MAX_MODELS, MAX_TOOLS
from ai_frameworks.langgraph_agent.mcp_local.protocol import public_diagnostics
from .durable_models import AgentRun


def drive_multi(run_id, team_factory=Team):
    from .durable_execution import append_event, finish
    while True:
        with transaction.atomic():
            run=AgentRun.objects.select_for_update().get(pk=run_id)
            if run.status!='running': return
            if run.mode!='multi' or run.in_flight: raise ValueError('Invalid run.')
            if run.cancel_requested: finish(run,'cancelled');return
            owner=run.owner_sub; objective=run.objective
            user=SimpleNamespace(is_authenticated=True,sub=owner)
            team=team_factory(user,run_id,objective,cancelled=lambda: AgentRun.objects.filter(pk=run_id,owner_sub=owner,cancel_requested=True).exists())
            state=deepcopy(run.checkpoint)
            node=run.next_node
            if not state:
                if node!='initialize':raise ValueError('Invalid checkpoint.')
                state=initial(user,objective,run_id);node='supervisor'
            validate(state,owner,run_id,objective)
            if node not in NODES:raise ValueError('Invalid checkpoint node.')
            run.in_flight=True;run.save(update_fields=['in_flight','updated_at'])
        nxt=team.step(state,node)
        validate(state,owner,run_id,objective)
        payload=dict(node='multi_'+node,status='completed' if state['status'] in ('running','completed') else state['status'],task_count=len(state['tasks']),tool_call_count=state['tool_calls'],model_call_count=state['model_calls'])
        if node in ROLES and ROLES[node]:
            diagnostic=public_diagnostics(getattr(team,'tool_diagnostics',{}))
            if diagnostic:
                payload.update(tool=ROLES[node],tool_status='error' if 'tool_error_code' in diagnostic else 'success',**diagnostic)
            elif state['status']=='running':payload.update(tool=ROLES[node],tool_status='success')
        with transaction.atomic():
            run=AgentRun.objects.select_for_update().get(pk=run_id)
            if run.status!='running' or not run.in_flight or run.owner_sub!=owner or run.mode!='multi':raise ValueError('Run changed.')
            append_event(run,payload)
            if run.cancel_requested or state['status']=='cancelled':finish(run,'cancelled',state=state);return
            if state['status']!='running':finish(run,state['status'],state['error'],state);return
            if nxt not in NODES:raise ValueError('Invalid next node.')
            run.checkpoint=state;run.next_node=nxt;run.in_flight=False
            run.save(update_fields=['checkpoint','next_node','in_flight','updated_at'])
