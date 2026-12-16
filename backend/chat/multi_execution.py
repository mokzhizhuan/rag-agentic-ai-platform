"""Durable node driver. Existing worker owns the shared PostgreSQL admission lock.
On worker loss, any started multi-agent checkpoint is interrupted, not replayed.
"""
from copy import deepcopy
from time import monotonic
from ai_frameworks.observability.agent_timing import ToolMeasurement, elapsed_ms
from types import SimpleNamespace
from django.db import transaction
from ai_frameworks.langgraph_agent.multi.engine import Team, initial, validate, NODES, ROLES, MAX_TASKS, MAX_MODELS, MAX_TOOLS, MultiError
from ai_frameworks.langgraph_agent.mcp_local.protocol import public_diagnostics
from ai_frameworks.langgraph_agent.multi import retrieval
from .durable_models import AgentRun
from . import approvals


def drive_multi(run_id, team_factory=Team):
    from .durable_execution import append_event, finish
    while True:
        with transaction.atomic():
            run=AgentRun.objects.select_for_update().get(pk=run_id)
            if run.status!='running': return
            if run.mode!='multi' or run.in_flight: raise ValueError('Invalid run.')
            if run.cancel_requested: finish(run,'cancelled');return
            owner=run.owner_sub; objective=run.objective; policy=run.approval_policy
            if policy not in ('automatic','manual'): raise ValueError('Invalid approval policy.')
            user=SimpleNamespace(is_authenticated=True,sub=owner)
            team=team_factory(user,run_id,objective,cancelled=lambda: AgentRun.objects.filter(pk=run_id,owner_sub=owner,cancel_requested=True).exists())
            state=deepcopy(run.checkpoint)
            node=run.next_node
            if not state:
                if node!='initialize':raise ValueError('Invalid checkpoint.')
                state=initial(user,objective,run_id);node='supervisor'
            validate(state,owner,run_id,objective)
            if node not in NODES:raise ValueError('Invalid checkpoint node.')
            prepare=False; prepared=None
            a=approvals.open_approval(run)
            if policy=='automatic' and a is not None:
                finish(run,'failed','approval_state_changed'); return
            if policy=='manual':
                if ROLES.get(node):
                    if a is None: prepare=True
                    else:
                        prepared=a.arguments
                        if not approvals.consume(run,a,ROLES[node],prepared): return
                elif a is not None:
                    finish(run,'failed','approval_state_changed'); return
            checkpoint_before = deepcopy(run.checkpoint)
            node_before = run.next_node
            run.in_flight=True;run.save(update_fields=['in_flight','updated_at'])
        if prepare:
            started=monotonic()
            try:
                args=team.prepare_tool(state,node)
                validate(state,owner,run_id,objective)
                preparation_ms=elapsed_ms(started)
            except MultiError as exc:
                with transaction.atomic():
                    run=AgentRun.objects.select_for_update().get(pk=run_id)
                    finish(run,'cancelled' if run.cancel_requested else 'failed', '' if run.cancel_requested else str(exc))
                return
            with transaction.atomic():
                run=AgentRun.objects.select_for_update().get(pk=run_id)
                if run.status!='running' or not run.in_flight or (run.owner_sub,run.objective,run.mode,run.approval_policy)!=(owner,objective,'multi',policy): raise ValueError('Run changed.')
                if run.checkpoint != checkpoint_before or run.next_node != node_before:
                    raise ValueError('Checkpoint changed.')
                if run.cancel_requested or state['status']=='cancelled': finish(run,'cancelled',state=state); return
                if args is None: raise ValueError('Missing prepared arguments.')
                approvals.pause(run,state,node,ROLES[node],args,preparation_ms=preparation_ms)
            return
        measurement=ToolMeasurement(team.tool) if ROLES.get(node) else None
        if measurement is not None: team.tool=measurement
        started=monotonic()
        nxt=team.step(state,node) if prepared is None else team.step(state,node,prepared=prepared)
        duration=elapsed_ms(started)
        validate(state,owner,run_id,objective)
        payload=dict(node='multi_'+node,status='completed' if state['status'] in ('running','completed') else state['status'],task_count=len(state['tasks']),tool_call_count=state['tool_calls'],model_call_count=state['model_calls'])
        payload['node_duration_ms']=duration
        structured=retrieval.classify(objective)
        if structured and node=='knowledge':
            payload.update(retrieval_round=1 if state['tool_calls']<=1 else 2, **retrieval.progress(structured,state['evidence']))
        if node in ROLES and ROLES[node]:
            diagnostic=public_diagnostics(getattr(team,'tool_diagnostics',{}))
            if diagnostic:
                payload.update(tool=ROLES[node],tool_status='error' if 'tool_error_code' in diagnostic else 'success',**diagnostic)
            elif state['status']=='running':payload.update(tool=ROLES[node],tool_status='success')
        if measurement is not None:
            payload.update(measurement.metadata())
            if measurement.duration is not None:
                payload['tool']=ROLES[node]
                # Distinguish a dispatched operation from pre-dispatch cancellation.
                # A returned operation may still fail output validation.
                payload['tool_status']='success' if measurement.returned and state['status']=='running' else 'error'
        with transaction.atomic():
            run=AgentRun.objects.select_for_update().get(pk=run_id)
            if run.status!='running' or not run.in_flight or (run.owner_sub,run.objective,run.mode,run.approval_policy)!=(owner,objective,'multi',policy):raise ValueError('Run changed.')
            if run.checkpoint != checkpoint_before or run.next_node != node_before:
                raise ValueError('Checkpoint changed.')
            append_event(run,payload)
            if run.cancel_requested or state['status']=='cancelled':finish(run,'cancelled',state=state);return
            if state['status']!='running':
                finish(run,state['status'],state['error'],state);return
            if nxt not in NODES:raise ValueError('Invalid next node.')
            run.checkpoint=state;run.next_node=nxt;run.in_flight=False
            run.save(update_fields=['checkpoint','next_node','in_flight','updated_at'])
