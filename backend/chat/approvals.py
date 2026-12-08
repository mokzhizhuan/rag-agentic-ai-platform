"""Durable human approvals. Every mutation holds the parent AgentRun row lock."""
from datetime import timedelta
from uuid import uuid4
from hmac import compare_digest
from django.utils import timezone
from ai_frameworks.langgraph_agent.advanced.registry import configured_transport, validate_arguments
from .approval_policy import operation_digest
from .durable_models import AgentApproval

OPEN = ('pending','approved')
TTL = timedelta(minutes=15)


def digest(run, tool, args, transport, approval_id, expires_at):
    return operation_digest(run_id=run.pk, owner=run.owner_sub, objective=run.objective,
                            mode=run.mode, node=run.next_node, state=run.checkpoint,
                            tool=tool, arguments=args, transport=transport,
                            approval_id=str(approval_id), expires_at=expires_at.isoformat())


def open_approval(run):
    return run.approvals.filter(status__in=OPEN).first()


def event(run, approval, status, metrics=None):
    from .durable_execution import append_event
    append_event(run, {'status':'approval_'+status, 'approval_id':str(approval.pk), 'tool':approval.tool, **(metrics or {})})


def close_open(run, status='cancelled'):
    for a in run.approvals.filter(status__in=OPEN):
        a.status=status; a.decided_at=a.decided_at or timezone.now()
        a.save(update_fields=['status','decided_at'])
        event(run,a,status)


def pause(run, state, node, tool, arguments, *, preparation_ms=None):
    if run.status!='running' or run.approval_policy!='manual' or open_approval(run):
        raise ValueError('Invalid approval boundary.')
    args=validate_arguments(tool,arguments)
    transport=configured_transport()
    run.checkpoint=state; run.next_node=node; run.in_flight=False; run.status='awaiting_approval'
    approval_id=uuid4(); expires_at=timezone.now()+TTL
    a=AgentApproval.objects.create(id=approval_id,run=run,tool=tool,arguments=args,transport=transport,
                                   checkpoint_digest=digest(run,tool,args,transport,approval_id,expires_at),expires_at=expires_at)
    run.save(update_fields=['checkpoint','next_node','in_flight','status','updated_at'])
    metrics={'model_call_count':state['model_calls'] if run.mode=='multi' else state['model_call_count']}
    if preparation_ms is not None: metrics['preparation_ms']=preparation_ms
    event(run,a,'pending',metrics)
    return a


def expire(run, a):
    from .durable_execution import finish
    a.status='expired'; a.decided_at=a.decided_at or timezone.now()
    a.save(update_fields=['status','decided_at']); event(run,a,'expired')
    finish(run,'failed','approval_expired')


def intact(run, a):
    try:
        return (a.run_id==run.pk and a.status in OPEN and a.consumed_at is None and
                ((a.status=='pending' and a.decided_at is None) or
                 (a.status=='approved' and a.decided_at is not None)) and
                run.approval_policy=='manual' and not run.in_flight and
                a.arguments==validate_arguments(a.tool,a.arguments) and
                compare_digest(a.checkpoint_digest,digest(run,a.tool,a.arguments,a.transport,a.pk,a.expires_at)) and
                a.transport==configured_transport())
    except (ValueError,TypeError,RuntimeError):
        return False


def decide(run, a, decision):
    """Returns HTTP status; caller has locked the run and verified owner."""
    from .durable_execution import finish
    if decision not in ('approve','reject') or a.run_id!=run.pk or a.status!='pending' or run.status!='awaiting_approval' or run.cancel_requested:
        return 409
    if a.expires_at<=timezone.now():
        expire(run,a); return 409
    if not intact(run,a):
        finish(run,'failed','approval_state_changed'); return 409
    a.status='approved' if decision=='approve' else 'rejected'; a.decided_at=timezone.now()
    a.save(update_fields=['status','decided_at']); event(run,a,a.status)
    if decision=='reject': finish(run,'failed','approval_rejected')
    else:
        run.status='queued'; run.save(update_fields=['status','updated_at'])
    return 200


def consume(run, a, tool, arguments):
    """Atomic with the caller's in-flight marker; never replay a consumed approval."""
    from .durable_execution import finish
    if run.status!='running' or run.cancel_requested or a.run_id!=run.pk:
        finish(run,'failed','approval_state_changed'); return False
    if a.status!='approved' or a.expires_at<=timezone.now():
        if a.status=='approved': expire(run,a)
        else: finish(run,'failed','approval_state_changed')
        return False
    if not intact(run,a) or a.tool!=tool or a.arguments!=validate_arguments(tool,arguments):
        finish(run,'failed','approval_state_changed'); return False
    # Private evidence collected before a potentially long pause must still be authorized.
    try:
        from ai_frameworks.langgraph_agent.mcp_local.client import verify_scope
        verify_scope(run.checkpoint.get('evidence' if run.mode=='multi' else 'retrieved_evidence',[]),run.owner_sub)
    except Exception:
        finish(run,'failed','approval_evidence_changed'); return False
    if a.expires_at<=timezone.now():
        expire(run,a); return False
    a.status='consumed'; a.consumed_at=timezone.now()
    a.save(update_fields=['status','consumed_at']); event(run,a,'consumed')
    return True
