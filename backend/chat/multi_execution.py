"""Durable node driver. Existing worker owns the shared PostgreSQL admission lock.
On worker loss, any started multi-agent checkpoint is interrupted, not replayed.
"""
from copy import deepcopy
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
            prepare=False; prepared=None
            if run.approval_policy=='manual':
                a=approvals.open_approval(run)
                if ROLES.get(node):
                    if a is None: prepare=True
                    else:
                        prepared=a.arguments
                        if not approvals.consume(run,a,ROLES[node],prepared): return
                elif a is not None:
                    finish(run,'failed','approval_state_changed'); return
            run.in_flight=True;run.save(update_fields=['in_flight','updated_at'])
        if prepare:
            try:
                args=team.prepare_tool(state,node)
                validate(state,owner,run_id,objective)
            except MultiError as exc:
                with transaction.atomic():
                    run=AgentRun.objects.select_for_update().get(pk=run_id)
                    finish(run,'cancelled' if run.cancel_requested else 'failed', '' if run.cancel_requested else str(exc))
                return
            with transaction.atomic():
                run=AgentRun.objects.select_for_update().get(pk=run_id)
                if run.status!='running' or not run.in_flight: raise ValueError('Run changed.')
                if run.cancel_requested or state['status']=='cancelled': finish(run,'cancelled',state=state); return
                if args is None: raise ValueError('Missing prepared arguments.')
                approvals.pause(run,state,node,ROLES[node],args)
            return
        nxt=team.step(state,node) if prepared is None else team.step(state,node,prepared=prepared)
        validate(state,owner,run_id,objective)
        payload=dict(node='multi_'+node,status='completed' if state['status'] in ('running','completed') else state['status'],task_count=len(state['tasks']),tool_call_count=state['tool_calls'],model_call_count=state['model_calls'])
        structured=retrieval.classify(objective)
        if structured and node=='knowledge':
            payload.update(retrieval_round=1 if state['tool_calls']<=1 else 2, **retrieval.progress(structured,state['evidence']))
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
            if state['status']!='running':
                if structured and state['status']=='completed':
                    # Recheck all retained evidence immediately before publishing,
                    # including evidence collected before a refinement/approval pause.
                    from ai_frameworks.langgraph_agent.mcp_local.client import verify_scope
                    try: verify_scope(state['evidence'],owner)
                    except Exception:
                        finish(run,'failed','retrieval_evidence_changed');return
                finish(run,state['status'],state['error'],state);return
            if nxt not in NODES:raise ValueError('Invalid next node.')
            run.checkpoint=state;run.next_node=nxt;run.in_flight=False
            run.save(update_fields=['checkpoint','next_node','in_flight','updated_at'])
