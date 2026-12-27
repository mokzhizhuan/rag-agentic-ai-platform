import os
from uuid import UUID
from django.db import connection, transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from ai_frameworks.langgraph_agent.security import safe_text
from ai_frameworks.langgraph_agent.advanced.owner_context import resolve_owner_context, OwnerAccessDenied
from chat.durable_models import AgentRun
from core.access import still_allowed
from core.rbac_policy import workflow_requirements
from .models import Workflow, WorkflowVersion, WorkflowRun
from .validation import inputs, TEMPLATES
from .execution_contracts import (
    canonical_definition as definition,
    normalized_inputs,
    requires_binding,
    requires_approval,
    operations,
    execution_selection,
)
from . import runtime_contracts, tool_workflow, governed_tools, artifact_workflow, artifact_execution
from django.http import HttpResponse
from .execution import ACTIVE, cancel, decide
from .adapters import registry
from . import bindings, provenance, publication


def owner(request):
    return resolve_owner_context(request.user, owns_conversation=lambda *_: False).owner_sub


def error(detail='Invalid workflow request.', status=400):
    return Response({'detail': detail}, status=status)


def lock_admission():
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(%s,%s)', [1101003, 2])


def uuid4_key(value):
    if not isinstance(value, str): raise ValueError('Invalid key.')
    key = UUID(value)
    if key.version != 4: raise ValueError('Invalid key.')
    return key


def version_data(v):
    return dict(number=v.number, definition=v.definition, published=v.published)


def workflow_data(w):
    return dict(id=str(w.pk), name=w.name, versions=[version_data(v) for v in sorted(w.versions.all(), key=lambda v: -v.number)[:20]])


def workflow_capacity(sub):
    active = WorkflowRun.objects.filter(status__in=ACTIVE)
    agents = AgentRun.objects.filter(status__in=ACTIVE)
    return {
        'full': (active.count() + agents.count() >= 10 or
                 active.filter(owner_sub=sub).count() + agents.filter(owner_sub=sub).count() >= 2),
        'history_full': WorkflowRun.objects.filter(owner_sub=sub).count() >= 200,
    }


def run_data(run, detail=False):
    result = dict(id=str(run.pk), workflow_id=str(run.version.workflow_id), version=run.version.number,
        status=run.status, cursor=run.cursor, steps=run.definition['steps'], created_at=run.created_at.isoformat(), error_code=run.error_code, cancel_requested=run.cancel_requested)
    spec = definition(run.definition)

    if requires_binding(spec):

        result.update(execution_selection(spec))

    if spec['schema'] in (3, 4, 5):
        result.update(
            schema=spec['schema'],
            steps=list(operations(spec)),
            configurable_steps=spec['steps'],
        )

    if detail:
        result.update(events=run.events, approval=None, answer='', sources=[], evaluation={}, question=run.inputs['question'])

        if requires_binding(spec):
            result['provenance'] = {}
        if spec['schema'] in (4, 5):
            result['tool_results'] = []
        if spec['schema'] == 5:
            result['artifact'] = None
        if run.status == 'awaiting_approval':
            result['approval'] = {k: run.approval[k] for k in ('id','expires_at')}
            if spec['schema'] in (4, 5):
                result['approval']['target'] = (artifact_workflow if spec['schema']==5 else tool_workflow).approval_target(spec)
        if run.status == 'completed':
            try:
                if spec['schema'] in (3, 4, 5):
                    {3:runtime_contracts,4:tool_workflow,5:artifact_workflow}[spec['schema']].validate_state(run)

                publication.lock_workflow_identity(run)
                publication.lock_evidence(
                    run.owner_sub, run.evidence, run.inputs['document_ids'],
                )

                evidence = registry(run.owner_sub, run.evidence, run.inputs['document_ids'], run.inputs['question'])
                from .adapters import evaluate

                if requires_binding(spec):

                    bindings.verify_binding(
                        run, evidence,
                        run.execution_binding['evidence']
                    )

                    if requires_approval(spec):

                        bindings.verify_approval_binding(
                            run, evidence,
                            run.approval_binding,
                        )

                if requires_binding(spec):

                    provenance.validate(
                        run,
                        run.provenance,
                        run.answer,
                    )

                if spec['schema'] in (4, 5):
                    governed_tools.lock_results(run)
                    governed_tools.verify_results(run)

                exported = None
                if spec['schema'] == 5:
                    record, _ = artifact_execution.completed_artifact(run)
                    if record is not None: exported = artifact_execution.metadata(run, record)

                evaluation = evaluate(run.answer, evidence)
                if evaluation['status'] not in ('literal_match','abstained'):
                    raise ValueError('Grounding invalid.')
                expected = evaluation if 'evaluate' in operations(spec) else {}
                if run.evaluation != expected:
                    raise ValueError('Evaluation changed.')
            except Exception:
                result['output_unavailable'] = True
            else:
                if spec['schema'] == 5: result['artifact'] = exported
                if spec['schema'] in (4, 5):
                    result['tool_results'] = [{k: row[k] for k in ('step_id','tool','transport','output','policy')} for row in run.tool_results]
                result.update(answer=run.answer, sources=[{k:r[k] for k in ('citation_id','document_id','chunk_index','filename','page')} for r in evidence], evaluation=run.evaluation)

                if requires_binding(spec):

                    result['provenance'] = {
                        key: run.provenance[key]
                        for key in (
                            'engine',
                            'provider',
                            'model',
                            'grounding_status',
                            'generation_performed',
                            'policy',
                        )
                        if key in run.provenance
                    }
    return result


def auth(fn):
    from functools import wraps
    @wraps(fn)
    def wrapped(request, *args, **kwargs):
        try: sub = owner(request)
        except OwnerAccessDenied: return error('Workflow access denied.', 403)
        return fn(request, sub, *args, **kwargs)
    return api_view(fn.methods if hasattr(fn, 'methods') else ['GET'])(permission_classes([IsAuthenticated])(wrapped))


def endpoint(methods):
    def decorate(fn):
        fn.methods = methods
        return auth(fn)
    return decorate


@endpoint(['GET','POST'])
def definitions(request, sub):
    if request.method == 'GET':
        return Response({'workflows': [workflow_data(w) for w in Workflow.objects.filter(owner_sub=sub).prefetch_related('versions').order_by('-created_at')[:50]], 'templates': TEMPLATES, 'governed_tools': governed_tools.catalog(), 'artifact_exports': artifact_workflow.catalog()})
    try:
        if type(request.data) is not dict or set(request.data) != {'name','definition'}: raise ValueError()
        name = safe_text(request.data['name'], 100, multiline=False)
        spec = definition(request.data['definition'])
    except (ValueError, TypeError): return error()
    with transaction.atomic():
        lock_admission()
        if Workflow.objects.filter(owner_sub=sub).count() >= 50: return error('Workflow limit reached.', 429)
        w = Workflow.objects.create(owner_sub=sub, name=name)
        WorkflowVersion.objects.create(workflow=w, number=1, definition=spec)
    return Response(workflow_data(w), status=201)


@endpoint(['GET','POST'])
def versions(request, sub, workflow_id):
    with transaction.atomic():
        w = Workflow.objects.select_for_update().filter(pk=workflow_id, owner_sub=sub).first()
        if w is None: return error('Not found.',404)
        if request.method == 'GET': return Response(workflow_data(w))
        try:
            spec = definition(request.data)
        except (ValueError, TypeError): return error()
        latest = w.versions.order_by('-number').first()
        if latest.number >= 20: return error('Version limit reached.',429)
        v = WorkflowVersion.objects.create(workflow=w, number=latest.number+1, definition=spec)
        return Response(version_data(v),status=201)


@endpoint(['POST'])
def publish(request, sub, workflow_id, number):
    if request.data != {}: return error()
    with transaction.atomic():
        w = Workflow.objects.select_for_update().filter(pk=workflow_id, owner_sub=sub).first()
        if w is None: return error('Not found.',404)
        v = w.versions.filter(number=number).first()
        if v is None: return error('Not found.',404)
        try: definition(v.definition)
        except ValueError: return error()
        v.published = True; v.save(update_fields=['published'])
        return Response(version_data(v))


@endpoint(['GET','POST'])
def runs(request, sub):
    if request.method == 'GET':
        extra = {}
        if request.query_params.get('capacity') == '1':
            extra['capacity'] = workflow_capacity(sub)
        return Response({**extra,'runs':[run_data(r) for r in WorkflowRun.objects.filter(owner_sub=sub, version__workflow__owner_sub=sub).select_related('version').order_by('-created_at')[:50]]})
    try:
        body = request.data
        if type(body) is not dict or set(body) != {'workflow_id','version','request_id','inputs'}: raise ValueError()
        workflow_id = UUID(body['workflow_id']); key = uuid4_key(body['request_id']); data = inputs(body['inputs'])
        if type(body['version']) is not int or not 1 <= body['version'] <= 20: raise ValueError()
    except (ValueError, TypeError, AttributeError): return error()
    if os.getenv('RAG_TASK_EXECUTION_MODE', 'polling') != 'celery': return error('Workflow requires Celery mode.',503)
    with transaction.atomic():
        lock_admission()
        v = WorkflowVersion.objects.filter(workflow_id=workflow_id, workflow__owner_sub=sub, number=body['version'], published=True).first()
        if v is None: return error('Not found.',404)
        try:
            data = normalized_inputs(v.definition, body['inputs'])
        except (ValueError, TypeError):
            return error()

        if not still_allowed(request.user, *workflow_requirements(operations(definition(v.definition)))):
            return error('Your account does not have the role for every step of this workflow.',403)
        existing = WorkflowRun.objects.select_for_update().filter(owner_sub=sub, request_id=key).first()
        if existing:
            if existing.version_id != v.pk or existing.inputs != data: return error('Idempotency conflict.',409)
            return Response(run_data(existing,True))
        try:
            spec = definition(v.definition)

            selection = bindings.require_supported_execution(
                spec
            )

            if requires_binding(spec):

                from .synthesis import configuration

                configuration(selection['engine'])

            registry(sub, [], data['document_ids'])
        except Exception: return error('Invalid or unavailable document scope.')
        capacity = workflow_capacity(sub)
        if capacity['full']: return error('Workflow queue full.',429)
        if capacity['history_full']: return error('Workflow history limit reached. Delete a finished run.',429)
        run = WorkflowRun.objects.create(owner_sub=sub, version=v, request_id=key, definition=v.definition, inputs=data)
        return Response(run_data(run,True),status=202)


@endpoint(['GET','DELETE'])
def detail(request, sub, run_id):
    with transaction.atomic():
        run = WorkflowRun.objects.select_for_update().filter(pk=run_id, owner_sub=sub, version__workflow__owner_sub=sub).first()
        if run is None: return error('Not found.',404)
        if request.method == 'DELETE':
            if run.status in ACTIVE: return error('Active run cannot be deleted.',409)
            if run.definition.get('schema') == 5:
                try: artifact_execution.delete_run(run)
                except ValueError: return error('Export cleanup unavailable.',409)
            else: run.delete()
            return Response(status=204)
        return Response(run_data(run,True))


@endpoint(['POST'])
def cancel_run(request, sub, run_id):
    if request.data != {}: return error()
    with transaction.atomic():
        run = WorkflowRun.objects.select_for_update().filter(pk=run_id, owner_sub=sub, version__workflow__owner_sub=sub).first()
        if run is None: return error('Not found.',404)
        cancel(run); return Response(run_data(run,True))


@endpoint(['POST'])
def approval(request, sub, run_id, approval_id):
    if type(request.data) is not dict or set(request.data) != {'decision'} or request.data['decision'] not in ('approve','reject'): return error()
    with transaction.atomic():
        run = WorkflowRun.objects.select_for_update().filter(pk=run_id, owner_sub=sub, version__workflow__owner_sub=sub).first()
        if run is None: return error('Not found.',404)
        ok = decide(run, approval_id, request.data['decision'])
        return Response(run_data(run,True),status=200 if ok else 409)


@endpoint(['GET'])
def artifact_download(request, sub, run_id):
    with transaction.atomic():
        run = WorkflowRun.objects.select_for_update().filter(pk=run_id,owner_sub=sub,version__workflow__owner_sub=sub).first()
        if run is None: return error('Not found.',404)
        try:
            record, payload = artifact_execution.completed_artifact(run)
            if record is None: return error('Not found.',404)
            meta = artifact_execution.metadata(run, record)
            response = HttpResponse(payload, content_type=artifact_workflow.FORMATS[record.format][1])
            response['Content-Disposition'] = 'attachment; filename="'+meta['filename']+'"'
            response['Content-Length'] = str(len(payload))
            response['Cache-Control'] = 'private, no-store'
            response['X-Content-Type-Options'] = 'nosniff'
            return response
        except Exception:
            return error('Not found.',404)
