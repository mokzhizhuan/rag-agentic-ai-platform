"""One bounded step per disposable Celery tick; database is authoritative.
Uncertain running steps fail closed rather than replaying model calls.
"""
from datetime import timedelta
from time import monotonic
from uuid import uuid4
from hmac import compare_digest
from django.db import transaction
from django.utils import timezone
from ai_frameworks.langgraph_agent.advanced.admission import locked_advanced_run
from .models import WorkflowRun
from .validation import definition, inputs, digest
from . import adapters

ACTIVE = ('queued', 'running', 'awaiting_approval')
TTL = timedelta(minutes=15)
RUN_TTL = timedelta(minutes=30)


def event(run, status, **data):
    run.events = [*run.events, dict(status=status, at=timezone.now().isoformat(), **data)][-32:]


def finish(run, status, code=''):
    run.status = status
    run.error_code = code
    run.finished_at = timezone.now()
    run.approval = {}
    if status != 'completed':
        run.answer = ''; run.evidence = []; run.evaluation = {}
    event(run, status)
    run.save()


def approval_digest(run, ident, expires):
    return digest([str(run.pk), run.owner_sub, run.definition, run.inputs, run.cursor, run.evidence, 'synthesize', ident, expires])


def pause(run):
    ident = str(uuid4()); expires = (timezone.now() + TTL).isoformat()
    run.approval = {'id': ident, 'expires_at': expires, 'digest': approval_digest(run, ident, expires)}
    run.status = 'awaiting_approval'
    event(run, 'awaiting_approval', step='approve')
    run.save()


def expired(run):
    from django.utils.dateparse import parse_datetime
    when = parse_datetime(run.approval.get('expires_at', ''))
    return when is None or timezone.is_naive(when) or when <= timezone.now()


def decide(run, ident, decision):
    if run.status != 'awaiting_approval' or run.cancel_requested or run.approval.get('id') != str(ident):
        return False
    a = run.approval
    if decision not in ('approve','reject'):
        return False
    if run.created_at + RUN_TTL <= timezone.now() or expired(run) or not compare_digest(a['digest'], approval_digest(run, a['id'], a['expires_at'])):
        finish(run, 'failed', 'approval_invalid'); return False
    if decision == 'reject':
        finish(run, 'cancelled', 'approval_rejected'); return True
    try:
        adapters.registry(run.owner_sub, run.evidence, run.inputs['document_ids'], run.inputs['question'])
    except Exception:
        finish(run, 'failed', 'evidence_changed'); return False
    # Consume once under row lock; the next tick rechecks evidence before use.
    run.approval = {}; run.cursor += 1; run.status = 'queued'
    event(run, 'approved', step='approve'); run.save(); return True


def cancel(run):
    if run.status in ACTIVE:
        run.cancel_requested = True
        if run.status != 'running': finish(run, 'cancelled')
        else: run.save(update_fields=['cancel_requested', 'updated_at'])


@transaction.atomic
def claim():
    # Shared advanced-agent session lock held by process_one across claim and step.
    for run in WorkflowRun.objects.select_for_update().filter(status='running'):
        finish(run, 'interrupted', 'uncertain_execution')
    for run in WorkflowRun.objects.select_for_update().filter(status__in=('queued','awaiting_approval')):
        if run.created_at + RUN_TTL <= timezone.now() or (run.status == 'awaiting_approval' and expired(run)):
            finish(run, 'failed', 'deadline_expired')
    run = WorkflowRun.objects.select_for_update().filter(status='queued').order_by('created_at', 'pk').first()
    if run is None: return None
    if run.cancel_requested: finish(run, 'cancelled'); return None
    run.status = 'running'; run.save(update_fields=['status','updated_at']); return run.pk


def step(run_id):
    run = WorkflowRun.objects.select_related('version__workflow').get(pk=run_id, status='running')
    if run.cancel_requested:
        with transaction.atomic():
            current = WorkflowRun.objects.select_for_update().get(pk=run_id)
            if current.status == 'running' and current.cancel_requested: finish(current, 'cancelled')
        return
    if run.owner_sub != run.version.workflow.owner_sub or not run.version.published or run.definition != run.version.definition:
        raise ValueError('Invalid run identity.')
    spec = definition(run.definition); data = inputs(run.inputs)
    name = spec['steps'][run.cursor]
    started = monotonic(); result = {}; calls = 0
    if name == 'retrieve':
        result['evidence'] = adapters.retrieve(run.owner_sub, data)
    elif name == 'approve':
        adapters.registry(run.owner_sub, run.evidence, data['document_ids'], data['question'])
    elif name == 'synthesize':
        registry = adapters.registry(run.owner_sub, run.evidence, data['document_ids'], data['question'])
        result['answer'], called = adapters.synthesize(data['question'], registry)
        calls = int(called)
    elif name == 'evaluate':
        registry = adapters.registry(run.owner_sub, run.evidence, data['document_ids'], data['question'])
        result['evaluation'] = adapters.evaluate(run.answer, registry)
    else: raise ValueError('Unknown step.')
    with transaction.atomic():
        current = WorkflowRun.objects.select_for_update().get(pk=run_id)
        if current.status != 'running' or any(getattr(current, k) != getattr(run, k) for k in ('owner_sub','version_id','definition','inputs','cursor','evidence','answer','approval')):
            raise ValueError('Run changed.')
        if current.cancel_requested: finish(current, 'cancelled'); return
        if current.created_at + RUN_TTL <= timezone.now(): finish(current, 'failed', 'deadline_expired'); return
        if name == 'approve': pause(current); return
        for key, value in result.items(): setattr(current, key, value)
        event(current, 'step_completed', step=name, duration_ms=round((monotonic()-started)*1000, 3), generation_calls=calls)
        current.cursor += 1
        if current.cursor == len(spec['steps']):
            evidence = adapters.registry(current.owner_sub, current.evidence, data['document_ids'], data['question'])
            if adapters.evaluate(current.answer, evidence)['status'] not in ('literal_match','abstained'):
                finish(current, 'failed', 'grounding_invalid'); return
            finish(current, 'completed')
        else:
            current.status = 'queued'; current.save()


def process_one():
    with locked_advanced_run():
        run_id = claim()
        if run_id is None: return False
        try: step(run_id)
        except Exception:
            with transaction.atomic():
                run = WorkflowRun.objects.select_for_update().get(pk=run_id)
                if run.status == 'running': finish(run, 'interrupted', 'step_failed')
        return True
