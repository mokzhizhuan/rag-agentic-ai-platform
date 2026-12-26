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
from core import access
from core.operational_log import correlation
from core.rbac_policy import workflow_requirements
from .models import WorkflowRun, WorkflowArtifact
from .validation import digest
from .execution_contracts import (
    canonical_definition as definition,
    normalized_inputs,
    requires_binding,
    approval_target,
    step_at,
    operations,
    resolve_current_step,
)
from . import runtime_contracts, tool_workflow, governed_tools, artifact_workflow, artifact_execution
from . import adapters, bindings, synthesis, provenance, publication

ACTIVE = ('queued', 'running', 'awaiting_approval')
TTL = timedelta(minutes=15)
RUN_TTL = timedelta(minutes=30)


def event(run, status, **data):
    run.events = [*run.events, dict(status=status, at=timezone.now().isoformat(), **data)][-32:]


def access_problem(run):
    """The roles every step of this run needs, checked again before work starts and before a result is kept."""
    try:
        needed = workflow_requirements(operations(definition(run.definition)))
    except ValueError:
        needed = {'workflow'}  # The step itself refuses an invalid definition and says why.
    return access.problem(run.owner_sub, *needed)


def finish(run, status, code=''):
    if status == 'completed' and access_problem(run):
        status, code = 'failed', 'access_revoked'
    run.status = status
    run.error_code = code
    run.finished_at = timezone.now()
    run.approval = {}
    if status != 'completed':
        if type(run.definition) is dict and run.definition.get('schema') == 5:
            artifact_execution.cancel_or_withhold(run)
        run.answer = ''; run.evidence = []; run.evaluation = {}
        run.provenance = {}
        run.approval_binding = {}
        run.execution_binding = {}
        run.tool_results = []
    event(run, status)
    run.save()


def approval_digest(run, ident, expires):
    payload = [
        str(run.pk), run.owner_sub, run.definition,
        run.inputs, run.cursor, run.evidence,
        approval_target(run.definition, run.cursor), ident, expires,
    ]

    if requires_binding(run.definition):
        payload.append(run.execution_binding)

    return digest(payload)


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

    if type(run.definition) is dict and run.definition.get('schema') in (3, 4, 5):
        try:
            {3:runtime_contracts,4:tool_workflow,5:artifact_workflow}[run.definition['schema']].validate_state(run)
        except (ValueError, TypeError):
            finish(run, 'failed', 'approval_invalid')
            return False

    if decision not in ('approve','reject'):
        return False
    if run.created_at + RUN_TTL <= timezone.now() or expired(run) or not compare_digest(a['digest'], approval_digest(run, a['id'], a['expires_at'])):
        finish(run, 'failed', 'approval_invalid'); return False
    if decision == 'reject':
        finish(run, 'cancelled', 'approval_rejected'); return True
    try:

        publication.lock_workflow_identity(run)
        publication.lock_evidence(
            run.owner_sub, run.evidence, run.inputs['document_ids'],
        )
        if run.created_at + RUN_TTL <= timezone.now() or expired(run):
            finish(run, 'failed', 'approval_invalid')
            return False

        evidence = adapters.registry(
            run.owner_sub, run.evidence,
            run.inputs['document_ids'],
            run.inputs['question'],
        )

        if requires_binding(run.definition):

            bindings.verify_runtime_binding(
                run, evidence, run.execution_binding
            )

            run.approval_binding = (
                bindings.create_approval_binding(
                    run, evidence, a
                )
            )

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
    waiting = WorkflowArtifact.objects.filter(job__status__in=('queued','running'), job__cancel_requested=False).values('run_id')
    run = WorkflowRun.objects.select_for_update().filter(status='queued').exclude(pk__in=waiting).order_by('created_at', 'pk').first()
    if run is None: return None
    if run.cancel_requested: finish(run, 'cancelled'); return None
    if access_problem(run): finish(run, 'failed', 'access_revoked'); return None
    run.status = 'running'; run.save(update_fields=['status','updated_at']); return run.pk


def step(run_id):
    run = WorkflowRun.objects.select_related('version__workflow').get(pk=run_id, status='running')
    if run.cancel_requested:
        with transaction.atomic():
            current = WorkflowRun.objects.select_for_update().get(pk=run_id)
            if current.status == 'running' and current.cancel_requested: finish(current, 'cancelled')
        return
    if run.created_at + RUN_TTL <= timezone.now():
        with transaction.atomic():
            current = WorkflowRun.objects.select_for_update().get(pk=run_id)
            if current.status == 'running':
                finish(current, 'cancelled' if current.cancel_requested else 'failed',
                       '' if current.cancel_requested else 'deadline_expired')
        return
    if run.owner_sub != run.version.workflow.owner_sub or not run.version.published or run.definition != run.version.definition:
        raise ValueError('Invalid run identity.')
    spec = definition(run.definition)
    data = normalized_inputs(spec, run.inputs)
    selection = bindings.require_supported_execution(spec)
    schema_two = requires_binding(spec)
    configurable = spec['schema'] in (3, 4, 5)
    tool_enabled = spec['schema'] in (4, 5)

    identity = step_at(spec, run.cursor)
    name = identity.operation

    resolved = None

    if configurable:
        compiled, resolved = resolve_current_step(run)

        if compiled.id != identity.id or compiled.operation != name:
            raise ValueError('Unexpected configurable step.')
    if name == 'artifact':
        if spec['schema'] != 5:
            raise ValueError('Artifact workflow required.')
        with transaction.atomic():
            current = WorkflowRun.objects.select_for_update().get(pk=run_id)
            if current.status != 'running' or any(getattr(current,k) != getattr(run,k) for k in ('owner_sub','version_id','definition','inputs','cursor','evidence','answer','approval','approval_binding','execution_binding','provenance','evaluation','tool_results')):
                raise ValueError('Run changed.')
            if current.cancel_requested:
                finish(current,'cancelled'); return
            if current.created_at + RUN_TTL <= timezone.now():
                finish(current,'failed','deadline_expired'); return
            outcome = artifact_execution.submit_or_collect(current)
            if outcome in ('submitted','waiting'):
                current.status = 'queued'
                if outcome == 'submitted': event(current,'artifact_queued',step_id=identity.id)
                current.save(); return
            if outcome == 'failed':
                finish(current,'failed','artifact_job_failed'); return
            if outcome not in ('completed','skipped'):
                raise ValueError('Invalid export outcome.')
            event(current,'artifact_'+outcome,step_id=identity.id)
            event(current,'step_completed',step='artifact',generation_calls=0)
            current.cursor += 1; current.status = 'completed'
            artifact_workflow.validate_state(current)
            finish(current,'completed'); return
    if tool_enabled and name in ('tool', 'synthesize', 'evaluate'):
        bindings.verify_execution_deadline(run)
    started = monotonic(); result = {}; calls = 0
    if name == 'retrieve':
        result['evidence'] = adapters.retrieve(
            run.owner_sub, resolved if configurable else data
        )
        if configurable:
            runtime_contracts.validate_references(
                result['evidence'], data['document_ids']
            )
    elif name == 'approve':

        registry = adapters.registry(
            run.owner_sub, run.evidence,
            data['document_ids'], data['question']
        )

        if schema_two:
            bindings.verify_runtime_binding(
                run, registry, run.execution_binding
            )

    elif name == 'tool':
        if not tool_enabled:
            raise ValueError('Tool workflow required.')
        registry = adapters.registry(run.owner_sub, run.evidence, data['document_ids'], data['question'])
        bindings.verify_bound_run(run, registry)
        governed_tools.verify_results(run)
        from django.utils.dateparse import parse_datetime
        approval_expiry = parse_datetime(run.approval_binding['expires_at'])
        def cancelled():
            return (min(run.created_at + RUN_TTL, approval_expiry) <= timezone.now() or not WorkflowRun.objects.filter(pk=run.pk, owner_sub=run.owner_sub, status='running', cancel_requested=False).exists())
        try:
            output = governed_tools.execute(resolved['step'], run.owner_sub, data, cancelled=cancelled)
        except Exception:
            if cancelled():
                with transaction.atomic():
                    current = WorkflowRun.objects.select_for_update().get(pk=run_id)
                    if current.status=='running':
                        finish(current, 'cancelled' if current.cancel_requested else 'failed', '' if current.cancel_requested else 'deadline_expired')
                return
            raise
        result['tool_results'] = [*run.tool_results, governed_tools.record(run, resolved['step'], output)]
    elif name == 'synthesize':

        registry = adapters.registry(
            run.owner_sub, run.evidence,
            data['document_ids'], data['question']
        )

        if schema_two:

            bindings.verify_bound_run(run, registry)
            if tool_enabled:
                governed_tools.verify_results(run)

            if configurable:
                if resolved['evidence'] != run.evidence:
                    raise ValueError('Resolved evidence changed.')
                if resolved.get('approval', {}) != run.approval_binding:
                    raise ValueError('Resolved approval changed.')

            outcome = synthesis.synthesize(
                selection['engine'],
                resolved['question'] if configurable else data['question'],
                registry,
            )

            if (
                outcome.engine != selection['engine']
                or outcome.provider != selection['provider']
            ):
                raise ValueError('Unexpected synthesis identity.')

            result['answer'] = outcome.answer

            result['provenance'] = {
                'engine': outcome.engine,
                'provider': outcome.provider,
                'model': outcome.model,
                'grounding_status': outcome.grounding_status,
                'generation_performed':
                    outcome.generation_performed,
                'policy': 'extractive-grounding-v1',
            }

            result['provenance'] = provenance.validate(
                run,
                result['provenance'],
                result['answer'],
            )

            calls = int(outcome.generation_performed)

        else:

            result['answer'], called = adapters.synthesize(
                data['question'], registry
            )

            calls = int(called)
    elif name == 'evaluate':
        registry = adapters.registry(run.owner_sub, run.evidence, data['document_ids'], data['question'])
        if configurable and resolved['evidence'] != run.evidence:
            raise ValueError('Resolved evaluation evidence changed.')
        result['evaluation'] = adapters.evaluate(
            resolved['answer'] if configurable else run.answer,
            registry,
        )
    else: raise ValueError('Unknown step.')
    with transaction.atomic():
        current = WorkflowRun.objects.select_for_update().get(pk=run_id)
        if current.status != 'running' or any(getattr(current, k) != getattr(run, k) for k in ('owner_sub','version_id','definition','inputs','cursor','evidence','answer','approval','approval_binding','execution_binding','provenance','evaluation','tool_results')):
            raise ValueError('Run changed.')
        if current.cancel_requested: finish(current, 'cancelled'); return
        if current.created_at + RUN_TTL <= timezone.now(): finish(current, 'failed', 'deadline_expired'); return

        publication.lock_workflow_identity(current)
        publication.lock_evidence(
            current.owner_sub, result.get('evidence', current.evidence),
            data['document_ids'],
        )

        if schema_two:
            if name == 'approve':

                approved_evidence = adapters.registry(
                    current.owner_sub,
                    current.evidence,
                    data['document_ids'],
                    data['question'],
                )

                bindings.verify_runtime_binding(
                    current,
                    approved_evidence,
                    current.execution_binding,
                )

            if current.created_at + RUN_TTL <= timezone.now():
                finish(current, 'failed', 'deadline_expired')
                return

        if tool_enabled and name in ('tool', 'synthesize', 'evaluate'):
            bindings.verify_execution_deadline(current)
            verified = adapters.registry(current.owner_sub, current.evidence, data['document_ids'], data['question'])
            bindings.verify_bound_run(current, verified)
            extra = result['tool_results'][-1] if name=='tool' else None
            governed_tools.lock_results(current, extra)
            governed_tools.verify_results(current)
            if extra is not None:
                if approval_expiry <= timezone.now():
                    finish(current, 'failed', 'approval_invalid'); return
                governed_tools.check_output(resolved['step'], extra['output'], current.owner_sub, data)
        if name == 'approve': pause(current); return
        if schema_two and name in ('synthesize', 'evaluate'):

            verified = adapters.registry(
                current.owner_sub, current.evidence,
                data['document_ids'], data['question']
            )

            bindings.verify_bound_run(current, verified)

            answer = result.get('answer', current.answer)

            provenance.validate(
                current,
                result.get('provenance', current.provenance),
                answer,
            )

            if adapters.evaluate(answer, verified)['status'] not in (
                'literal_match', 'abstained'
            ):
                finish(current, 'failed', 'grounding_invalid')
                return

        if current.created_at + RUN_TTL <= timezone.now(): finish(current, 'failed', 'deadline_expired'); return
        for key, value in result.items():
            setattr(current, key, value)

        if schema_two and name == 'retrieve':

            verified = adapters.registry(
                current.owner_sub, current.evidence,
                data['document_ids'], data['question']
            )

            current.execution_binding = (
                bindings.create_runtime_binding(
                    current, verified
                )
            )

        if tool_enabled and name == 'tool':
            event(current, 'tool_completed', step_id=identity.id, tool=resolved['step']['tool'], transport=resolved['step']['transport'])
        event(current, 'step_completed', step=name, duration_ms=round((monotonic()-started)*1000, 3), generation_calls=calls)
        current.cursor += 1

        if configurable:
            current.status = (
                'completed'
                if current.cursor == len(spec['steps'])
                else 'queued'
            )
            {3:runtime_contracts,4:tool_workflow,5:artifact_workflow}[spec['schema']].validate_state(current)
            if tool_enabled:
                governed_tools.verify_results(current)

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
        try:
            with correlation(WorkflowRun.objects.values_list('trace', flat=True).get(pk=run_id)): step(run_id)
        except Exception:
            with transaction.atomic():
                run = WorkflowRun.objects.select_for_update().get(pk=run_id)
                if run.status == 'running': finish(run, 'interrupted', 'step_failed')
        return True
