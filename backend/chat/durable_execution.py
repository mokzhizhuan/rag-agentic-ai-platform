"""Durable, sequential controller driver. Commit before and after each node.
Uncertain in-flight nodes are never replayed automatically. Only settled boundaries
without retrieved private evidence may resume after worker loss.
"""
from types import SimpleNamespace
from copy import deepcopy
from uuid import uuid4
from time import monotonic
from ai_frameworks.observability.agent_timing import ToolMeasurement, elapsed_ms
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from ai_frameworks.langgraph_agent.advanced.controller import Controller
from ai_frameworks.langgraph_agent.mcp_local.protocol import public_diagnostics
from ai_frameworks.langgraph_agent.advanced.runtime_validation import validate_runtime
from ai_frameworks.langgraph_agent.security import publication_guard
from ai_frameworks.langgraph_agent.advanced.lifecycle import TERMINAL
from ai_frameworks.langgraph_agent.advanced.admission import locked_advanced_run
from ai_frameworks.langgraph_agent.advanced.api_adapter import progress_payload, result_metadata
from ai_frameworks.observability.models import Execution
from ai_frameworks.observability.privacy import sanitize_metadata, sanitize_nodes
from core import access
from core.operational_log import correlation
from .durable_models import AgentRun, AgentEvent
from . import approvals

ACTIVE = ('queued','running','awaiting_approval')
MAX_RECOVERIES = 3
NODES = {'initialize':'advanced_initialize','plan':'advanced_plan','tool':'advanced_tool','observe':'advanced_observe','final':'advanced_finalize'}


def append_event(run, payload):
    # Caller holds the run row lock; all writers use the same lock.
    last = run.events.order_by('-sequence').values_list('sequence',flat=True).first() or 0
    AgentEvent.objects.create(run=run,sequence=last+1,payload=payload)


def finish(run, status, code='', state=None):
    if status=='completed' and access.problem(run.owner_sub,'agent','knowledge.read'):
        status='failed'; code='access_revoked'; state=None
    if status=='completed':
        try:
            if state is None: raise ValueError('Missing result.')
            if run.mode!='research': publication_guard(state['evidence'] if run.mode=='multi' else state['retrieved_evidence'],
                              run.owner_sub,state['answer'] if run.mode=='multi' else state['final_answer'])
        except Exception:
            status='failed'; code='retrieval_evidence_changed'; state=None
    approvals.close_open(run)
    run.answer=''; run.sources=[]
    run.status=status; run.error_code=code; run.finished_at=timezone.now()
    # A stopped research run may be continued. Its checkpoint holds passage IDs, never passage text.
    if not (run.mode=='research' and status in ('cancelled','interrupted')): run.checkpoint={}
    run.in_flight=False; run.next_node='end'
    if status=='completed' and state is not None:
        run.answer=state['final_answer'] if run.mode=='single' else state['answer']
        # No raw document passages are kept in completed run records.
        run.sources=state['sources'] if run.mode=='research' else [{k:p[k] for k in ('document_id','chunk_index','page','filename','similarity')} for p in (state['evidence'] if run.mode=='multi' else state['retrieved_evidence'])]
    run.save()
    if code in ('approval_state_changed','approval_evidence_changed','retrieval_evidence_changed','invalid_state','access_revoked'):
        append_event(run, {'status':'security_denied','error_code':code})
    append_event(run, {'status':status,'error_code':code})
    meta={'engine':'langgraph','provider':'ollama','route':{'multi':'multi','research':'knowledge_search'}.get(run.mode,'advanced'),'status':{'completed':'success','cancelled':'cancelled','interrupted':'interrupted'}.get(status,'error')}
    if state is not None and run.mode=='multi':
        meta.update(multi_tasks=len(state['tasks']),multi_model_calls=state['model_calls'],agent_tool_calls=state['tool_calls'],retrieved_chunks=len(state['evidence']))
    elif state is not None and run.mode=='research': meta.update(retrieved_chunks=state['retrieved'])
    elif state is not None: meta.update(result_metadata(state))
    Execution.objects.create(owner_sub=run.owner_sub,source='chat',started_at=run.created_at,ended_at=run.finished_at,
        metadata=sanitize_metadata(meta),nodes=sanitize_nodes(list(run.events.exclude(payload__node__isnull=True).values_list('payload__node',flat=True)) if run.mode!='single' else (state['execution_path'] if state else [])))


@transaction.atomic
def cancel_run(owner, run_id):
    run=AgentRun.objects.select_for_update().get(pk=run_id,owner_sub=owner)
    if run.status in ACTIVE:
        run.cancel_requested=True
        if run.status in ('queued','awaiting_approval'): finish(run,'cancelled')
        else: run.save(update_fields=['cancel_requested','updated_at'])
    return run


@transaction.atomic
def resume_run(owner, run_id):
    """Queue a stopped research run again. Returns (run, accepted)."""
    run=AgentRun.objects.select_for_update().get(pk=run_id,owner_sub=owner)
    if run.mode!='research' or run.status not in ('cancelled','interrupted') or run.events.filter(payload__status='resumed').count()>=MAX_RECOVERIES:
        return run, False
    run.status='queued'; run.retry_at=None; run.cancel_requested=False; run.finished_at=None; run.error_code=''; run.next_node='initialize'
    run.save(); append_event(run,{'status':'resumed'})
    return run, True


@transaction.atomic
def claim_next():
    # Called only while holding the shared cross-process advanced admission lock.
    # Expire bounded pending/approved requests even if no other work is queued.
    for pending in AgentRun.objects.select_for_update().filter(status__in=('awaiting_approval','queued')).order_by('pk'):
        a=approvals.open_approval(pending)
        if a and a.expires_at<=timezone.now(): approvals.expire(pending,a)
    run=AgentRun.objects.select_for_update().filter(status='running').order_by('created_at').first()
    if run:
        # Crash while executing a node: the operation may already have happened.
        # Never repeat it or refund budgets. Evidence-bearing checkpoints are not replayed.
        if run.mode=='research':
            run.lease=uuid4(); run.save(update_fields=['lease','updated_at'])
            # Search steps only read, and a repeated model request is refused by its ID, so continuing is safe.
            if run.cancel_requested: finish(run,'cancelled'); return None
            if run.events.filter(payload__status='recovered').count()>=MAX_RECOVERIES:
                finish(run,'interrupted','uncertain_execution'); return None
            append_event(run,{'status':'recovered'})
            return run.pk
        if not run.in_flight and run.approval_policy=='manual' and approvals.open_approval(run):
            a=approvals.open_approval(run)
            if a.status=='approved' and approvals.intact(run,a) and not run.cancel_requested:
                return run.pk
            finish(run,'interrupted','approval_state_changed'); return None
        if run.in_flight or (run.mode=='multi' and run.checkpoint) or run.checkpoint.get('retrieved_evidence') or any(r.get('name')=='knowledge_search' for r in run.checkpoint.get('tool_history',[])):
            finish(run,'interrupted','uncertain_execution'); return None
        if run.cancel_requested:
            finish(run,'cancelled'); return None
        return run.pk
    due=Q(retry_at=None)|Q(retry_at__lte=timezone.now())
    run=AgentRun.objects.select_for_update().filter(due,status='queued').order_by('created_at').first()
    if not run: return None
    run.status='running'; run.lease=uuid4(); run.retry_at=None; run.save(update_fields=['status','lease','retry_at','updated_at'])
    append_event(run,{'status':'running'})
    return run.pk


def drive(run_id, controller_factory=Controller):
    # No database transaction held during provider or tool calls.
    while True:
        with transaction.atomic():
            run=AgentRun.objects.select_for_update().get(pk=run_id)
            if run.status!='running': return
            if run.in_flight: raise RuntimeError('Unsettled node.')
            if run.cancel_requested:
                finish(run,'cancelled'); return
            owner=run.owner_sub; node=run.next_node; objective=run.objective; policy=run.approval_policy
            if run.mode!='single' or policy not in ('automatic','manual'): raise ValueError('Invalid run.')
            state=deepcopy(run.checkpoint)
            controller=controller_factory(SimpleNamespace(is_authenticated=True,sub=owner),cancelled=lambda: AgentRun.objects.filter(pk=run_id,owner_sub=owner,cancel_requested=True).exists())
            if not state:
                if node!='initialize': raise ValueError('Invalid checkpoint.')
                state=controller.initial(run.objective,'ollama'); state['run_id']=str(run.pk)
            validate_runtime(state)
            if state['owner_sub']!=owner or state['run_id']!=str(run.pk) or state['objective']!=run.objective or state['conversation_id'] is not None or state['provider']!='ollama': raise ValueError('Invalid checkpoint identity.')
            if node not in NODES or (node=='tool')!=(state['pending_tool_call'] is not None): raise ValueError('Invalid checkpoint node.')
            a=approvals.open_approval(run)
            if policy=='automatic' and a is not None:
                finish(run,'failed','approval_state_changed'); return
            if policy=='manual':
                if node=='tool':
                    call=state['pending_tool_call']
                    if not call: raise ValueError('Missing pending tool.')
                    if a is None:
                        approvals.pause(run,state,node,call['name'],call['arguments']); return
                    if not approvals.consume(run,a,call['name'],call['arguments']): return
                elif a is not None:
                    finish(run,'failed','approval_state_changed'); return
            checkpoint_before = deepcopy(run.checkpoint)
            node_before = run.next_node
            run.in_flight=True; run.save(update_fields=['in_flight','updated_at'])
        measurement=ToolMeasurement(controller.tool) if node=='tool' else None
        if measurement is not None: controller.tool=measurement
        started=monotonic()
        if node=='initialize':
            controller.initialize(state); nxt='plan'
        else:
            nxt=getattr(controller,{'plan':'plan','tool':'execute','observe':'observe','final':'final'}[node])(state) or 'end'
        duration=elapsed_ms(started)
        validate_runtime(state)
        event={'node':NODES[node],**{k:state[k] for k in ('iteration_count','tool_call_count','model_call_count')}}
        if node=='tool' and state['tool_history']:
            t=state['tool_history'][-1]; event.update(tool=t['name'],tool_status=t['status'],**public_diagnostics(getattr(controller,'tool_diagnostics',{})))
        with transaction.atomic():
            run=AgentRun.objects.select_for_update().get(pk=run_id)
            if run.status!='running' or not run.in_flight or (run.owner_sub,run.objective,run.mode,run.approval_policy)!=(owner,objective,'single',policy): raise RuntimeError('Run changed unexpectedly.')
            if run.checkpoint != checkpoint_before or run.next_node != node_before:
                raise ValueError('Checkpoint changed.')
            payload=progress_payload(event)
            payload['node_duration_ms']=duration
            if measurement is not None: payload.update(measurement.metadata())
            append_event(run,payload)
            if state['status'] in TERMINAL:
                # Cancellation accepted before result commit wins, unlike a late request.
                if run.cancel_requested and state['status']=='completed': finish(run,'cancelled',state=state)
                else: finish(run,state['status'],state['error_code'] or '',state)
                return
            if nxt not in NODES: raise RuntimeError('Invalid next node.')
            run.checkpoint=state; run.next_node=nxt; run.in_flight=False
            run.save(update_fields=['checkpoint','next_node','in_flight','updated_at'])


def process_one():
    with locked_advanced_run():
        run_id=claim_next()
        if run_id is None: return False
        run=AgentRun.objects.get(pk=run_id)
        with correlation(run.trace): return _work(run)


def _work(run):
    run_id, mode, lease = run.pk, run.mode, run.lease
    try:
        if access.problem(run.owner_sub,'agent','knowledge.read'):
            with transaction.atomic():
                finish(AgentRun.objects.select_for_update().get(pk=run_id),'failed','access_revoked')
            return True
        if mode=='research':
            from .research_execution import drive_research
            drive_research(run_id)
        elif mode=='multi':
            from .multi_execution import drive_multi
            drive_multi(run_id)
        else: drive(run_id)
    except Exception:
        with transaction.atomic():
            run=AgentRun.objects.select_for_update().get(pk=run_id)
            # A worker that lost its lease must not stop the run that another one continues.
            if run.status=='running' and run.lease==lease: finish(run,'interrupted','execution_error')
    return True
