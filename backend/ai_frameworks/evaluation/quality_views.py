"""Owner-isolated quality engineering API; no model calls in HTTP handlers."""
import os
from functools import wraps
from uuid import uuid4
from django.db import connection, transaction
from django.db.models.deletion import ProtectedError
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from ai_frameworks.langgraph_agent.advanced.owner_context import resolve_owner_context, OwnerAccessDenied
from ai_frameworks.langgraph_agent.security import safe_text
from .models import QualityDataset, QualityJob

QUALITY_GLOBAL_LIMIT = 10
QUALITY_OWNER_LIMIT = 2
QUALITY_HISTORY_LIMIT = 100

from .quality_contract import (ENGINES, SEMANTIC_METRICS, POLICY, SEMANTIC_PROFILE,
    cases, digest, key, engine_selection)
from .quality_execution import ACTIVE, cancel, compatible, identities
from . import quality_capture as adapter


def error(detail='Invalid evaluation request.',status=400):
    return Response({'detail':detail},status=status)


def endpoint(methods):
    def decorate(fn):
        @wraps(fn)
        def wrapped(request,*args,**kwargs):
            try: owner=resolve_owner_context(request.user,owns_conversation=lambda *_:False).owner_sub
            except OwnerAccessDenied: return error('Evaluation access denied.',403)
            return fn(request,owner,*args,**kwargs)
        return api_view(methods)(permission_classes([IsAuthenticated])(wrapped))
    return decorate


def admission_lock():
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(%s,%s)',[1101003,3])


def dataset_data(d):
    return dict(id=str(d.pk),series_id=str(d.series_id),number=d.number,name=d.name,
                cases=d.cases,digest=d.digest,created_at=d.created_at.isoformat(),published=True)


def job_data(job,detail=False):
    data=dict(id=str(job.pk),dataset_id=str(job.dataset_id),baseline_id=str(job.baseline_id) if job.baseline_id else None,
        status=job.status,cursor=job.cursor,total=len(identities(job.dataset,job.configuration)),
        cancel_requested=job.cancel_requested,error_code=job.error_code,created_at=job.created_at.isoformat(),
        configuration=job.configuration,gate_status=job.gate.get('status'))
    if detail:
        pending = identities(job.dataset,job.configuration)[job.cursor:job.cursor+1]
        data.update(results=job.results,gate=job.gate,next_item=dict(case_id=pending[0][0],engine=pending[0][1]) if pending else None)
    return data


@endpoint(['GET','POST'])
def datasets(request,owner):
    if request.method == 'GET':
        return Response({'datasets':[dataset_data(d) for d in QualityDataset.objects.filter(owner_sub=owner).order_by('-created_at')[:100]],
            'engines':ENGINES,'semantic_metrics':SEMANTIC_METRICS,'policy':POLICY,'semantic_profile':SEMANTIC_PROFILE})
    try:
        body=request.data
        if type(body) is not dict or set(body) != {'name','cases','previous_id'}: raise ValueError()
        name=safe_text(body['name'],100,multiline=False)
        normalized=cases(body['cases'])
        for case in normalized:
            safe_text(case['question'],1000)
            safe_text(case['reference'],2000,minimum=0)
            for p in case['expected_phrases']+case['forbidden_phrases']: safe_text(p,200)
        previous=key(body['previous_id']) if body['previous_id'] is not None else None
        # No generation or semantic evaluation during publication.
        from knowledge.embeddings import config
        from knowledge.document_scope import validate_document_scope
        provider,model=config()
        if provider != 'ollama': raise ValueError()
        validate_document_scope(owner,sorted({d for c in normalized for d in c['document_ids']}),provider,model)
    except (ValueError,TypeError,KeyError): return error('Invalid dataset or unavailable document scope.')
    with transaction.atomic():
        admission_lock()
        if QualityDataset.objects.filter(owner_sub=owner).count() >= 100:
            return error('Dataset version limit reached.',429)
        series,number=uuid4(),1
        if previous is not None:
            old=QualityDataset.objects.filter(pk=previous,owner_sub=owner).first()
            if old is None: return error('Not found.',404)
            latest=QualityDataset.objects.filter(owner_sub=owner,series_id=old.series_id).order_by('-number').first()
            if latest.pk != old.pk or latest.number >= 20 or name != old.name:
                return error('Use the latest version and the original dataset name.',409)
            series,number=old.series_id,old.number+1
        dataset=QualityDataset.objects.create(owner_sub=owner,series_id=series,number=number,name=name,
            cases=normalized,digest=digest(normalized))
    return Response(dataset_data(dataset),status=201)


@endpoint(['GET','POST'])
def jobs(request,owner):
    if request.method == 'GET':
        extra = {}
        if request.query_params.get('capacity') == '1':
            active = QualityJob.objects.filter(status__in=ACTIVE)
            extra['capacity'] = {
                'full': active.count() >= QUALITY_GLOBAL_LIMIT or active.filter(owner_sub=owner).count() >= QUALITY_OWNER_LIMIT,
                'history_full': QualityJob.objects.filter(owner_sub=owner).count() >= QUALITY_HISTORY_LIMIT,
            }
        return Response({**extra, 'jobs':[job_data(j) for j in QualityJob.objects.filter(owner_sub=owner,dataset__owner_sub=owner)
            .select_related('dataset').order_by('-created_at')[:100]]})
    try:
        body=request.data
        if type(body) is not dict or set(body) != {'dataset_id','request_id','engines','semantic','baseline_id'}: raise ValueError()
        dataset_id=key(body['dataset_id']); request_id=key(body['request_id'])
        baseline_id=key(body['baseline_id']) if body['baseline_id'] is not None else None
        engines=engine_selection(body['engines']); semantic=body['semantic']
        if type(semantic) is not bool: raise ValueError()
    except (ValueError,TypeError,KeyError): return error()
    if os.getenv('RAG_TASK_EXECUTION_MODE','polling') != 'celery':
        return error('Quality jobs require Celery execution mode.',503)
    with transaction.atomic():
        admission_lock()
        dataset=QualityDataset.objects.filter(pk=dataset_id,owner_sub=owner).first()
        if dataset is None: return error('Not found.',404)
        existing=QualityJob.objects.filter(owner_sub=owner,request_id=request_id).select_related('dataset').first()
        if existing:
            if (existing.dataset_id != dataset_id or existing.baseline_id != baseline_id
                    or existing.configuration['engines'] != engines or existing.configuration['semantic'] != semantic):
                return error('Idempotency conflict.',409)
            return Response(job_data(existing,True))
        active=QualityJob.objects.filter(status__in=ACTIVE)
        if active.count() >= QUALITY_GLOBAL_LIMIT or active.filter(owner_sub=owner).count() >= QUALITY_OWNER_LIMIT:
            return error('Evaluation queue full.',429)
        if QualityJob.objects.filter(owner_sub=owner).count() >= QUALITY_HISTORY_LIMIT:
            return error('Evaluation history limit reached. Delete an unused finished job.',429)
        base=None
        if baseline_id is not None:
            base=QualityJob.objects.select_for_update().filter(pk=baseline_id,owner_sub=owner,dataset__owner_sub=owner).first()
            if base is None: return error('Not found.',404)
        try:
            if cases(dataset.cases) != dataset.cases or digest(dataset.cases) != dataset.digest: raise ValueError()
            configuration=adapter.bind_configuration(owner,dataset,engines,semantic)
        except Exception:
            return error('Evaluation configuration or corpus unavailable.')
        job=QualityJob(owner_sub=owner,dataset=dataset,request_id=request_id,baseline=base,configuration=configuration)
        if base is not None and not compatible(base,job):
            return error('Baseline must be a passing completed job with identical dataset and configuration.',409)
        job.save()
    return Response(job_data(job,True),status=202)


@endpoint(['GET','DELETE'])
def job_detail(request,owner,job_id):
    with transaction.atomic():
        job=QualityJob.objects.select_for_update().filter(pk=job_id,owner_sub=owner,dataset__owner_sub=owner).select_related('dataset').first()
        if job is None: return error('Not found.',404)
        if request.method == 'DELETE':
            if job.status in ACTIVE: return error('Active job cannot be deleted.',409)
            try: job.delete()
            except ProtectedError: return error('Job is a baseline for another job.',409)
            return Response(status=204)
        return Response(job_data(job,True))


@endpoint(['POST'])
def job_cancel(request,owner,job_id):
    if request.data != {}: return error()
    with transaction.atomic():
        job=QualityJob.objects.select_for_update().filter(pk=job_id,owner_sub=owner,dataset__owner_sub=owner).select_related('dataset').first()
        if job is None: return error('Not found.',404)
        cancel(job)
        return Response(job_data(job,True))


@endpoint(['GET'])
def execution_review(request,owner,kind,run_id):
    """Retrospective lifecycle review only; never launch or approve an agent."""
    from chat.durable_models import AgentRun
    from enterprise_workflows.models import WorkflowRun
    from enterprise_workflows.adapters import registry, evaluate
    from .quality_contract import number
    if kind == 'workflow':
        run=WorkflowRun.objects.filter(pk=run_id,owner_sub=owner,version__workflow__owner_sub=owner).first()
        if run is None: return error('Not found.',404)
        events=run.events
        data=dict(kind=kind,status=run.status,completed_steps=run.cursor,total_steps=len(run.definition['steps']),
            generation_calls=sum(e['generation_calls'] for e in events if type(e.get('generation_calls')) is int and e['generation_calls']>=0),
            processing_ms=round(sum(e['duration_ms'] for e in events if number(e.get('duration_ms'))),3),
            approval_required='approve' in run.definition['steps'],approval_observed=any(e.get('status')=='approved' for e in events),
            evaluation_status='not_available',review_scope='recorded lifecycle and current literal evidence; not semantic correctness')
        if run.status == 'completed':
            try:
                evidence=registry(owner,run.evidence,run.inputs['document_ids'],run.inputs['question'])
                report=evaluate(run.answer,evidence)
                data['evaluation_status']=report['status']
                data['literal_evaluation']={k:report[k] for k in ('claim_count','literal_match_count','citation_coverage') if k in report}
            except Exception: data['evaluation_status']='evidence_unavailable'
    elif kind == 'agent':
        run=AgentRun.objects.filter(pk=run_id,owner_sub=owner).first()
        if run is None: return error('Not found.',404)
        data=dict(kind=kind,status=run.status,mode=run.mode,approval_policy=run.approval_policy,
            event_count=run.events.count(),approval_count=run.approvals.count() if hasattr(run,'approvals') else None,
            review_scope='recorded lifecycle only; not semantic correctness or independent tool verification')
    else: return error('Not found.',404)
    if run.finished_at:
        data['elapsed_ms']=round((run.finished_at-run.created_at).total_seconds()*1000,3)
    return Response(data)
