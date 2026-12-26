from uuid import UUID
from django.db import connection, transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from ai_frameworks.langgraph_agent.advanced.owner_context import resolve_owner_context, OwnerAccessDenied
from .durable_models import AgentRun
from .durable_execution import cancel_run, resume_run, ACTIVE
from knowledge import answer_access
from knowledge.research_chat import enabled as research_enabled
from . import approvals
from ai_frameworks.langgraph_agent.security import safe_text


def owner(request):
    return resolve_owner_context(request.user,owns_conversation=lambda *_:False).owner_sub


def serialize(run, detail=False):
    result={'id':str(run.pk),'objective':run.objective,'mode':run.mode,'approval_policy':run.approval_policy,'status':run.status,'cancel_requested':run.cancel_requested,'created_at':run.created_at.isoformat(),'error_code':run.error_code,
            'retry_at':run.retry_at.isoformat() if run.retry_at and run.status=='queued' else None,
            'resumable':run.mode=='research' and run.status in ('cancelled','interrupted')}
    if detail:
        (answer,sources),=answer_access.reopen(run.owner_sub,[(run.answer,run.sources,run.mode=='research')])
        result.update(answer=answer,sources=sources,events=list(run.events.values_list('payload',flat=True)[:100]))
        a=approvals.open_approval(run)
        result['approval']=None if a is None else dict(id=str(a.pk),tool=a.tool,arguments=a.arguments,transport=a.transport,status=a.status,expires_at=a.expires_at.isoformat())
    return result


def lock_queue():
    # Serialize enqueue across processes; bound outstanding work globally.
    with connection.cursor() as cur: cur.execute('SELECT pg_advisory_xact_lock(%s,%s)',[1101003,2])


def queue_full(sub):
    from enterprise_workflows.models import WorkflowRun
    workflows = WorkflowRun.objects.filter(status__in=ACTIVE)
    return (AgentRun.objects.filter(status__in=ACTIVE).count()+workflows.count()>=10
            or AgentRun.objects.filter(owner_sub=sub,status__in=ACTIVE).count()+workflows.filter(owner_sub=sub).count()>=2)


@api_view(['GET','POST'])
@permission_classes([IsAuthenticated])
def runs(request):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    if request.method=='GET':
        return Response({'runs':[serialize(r) for r in AgentRun.objects.filter(owner_sub=sub).order_by('-created_at')[:50]]})
    data=request.data
    if type(data) is not dict or not {'objective','request_id'}<=set(data) or set(data)-{'objective','request_id','mode','approval_policy'}: return Response({'detail':'Invalid request.'},status=400)
    objective=data['objective']
    mode=data.get('mode','single')
    policy=data.get('approval_policy','automatic')
    if policy not in ('automatic','manual'): return Response({'detail':'Invalid approval policy.'},status=400)
    if mode=='research' and (policy!='automatic' or not research_enabled()): return Response({'detail':'Research runs only search and use automatic approval.'},status=400)
    if mode not in ('single','multi','research'): return Response({'detail':'Invalid mode.'},status=400)
    try:
        key=UUID(data['request_id'])
        if key.version!=4: raise ValueError()
        objective=safe_text(objective,1500,minimum=2)
    except (ValueError,TypeError,AttributeError): return Response({'detail':'Invalid request.'},status=400)
    with transaction.atomic():
        lock_queue()
        run=AgentRun.objects.filter(owner_sub=sub,request_id=key).first()
        if run:
            if run.objective!=objective.strip() or run.mode!=mode or run.approval_policy!=policy: return Response({'detail':'Idempotency conflict.'},status=409)
            return Response(serialize(run,True))
        if queue_full(sub): return Response({'detail':'Agent queue full.'},status=429,headers={'Retry-After':'10'})
        run=AgentRun.objects.create(owner_sub=sub,request_id=key,objective=objective.strip(),mode=mode,approval_policy=policy)
    return Response(serialize(run,True),status=202)


@api_view(['GET','DELETE'])
@permission_classes([IsAuthenticated])
def run_detail(request, run_id):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    with transaction.atomic():
        run=AgentRun.objects.select_for_update().filter(pk=run_id,owner_sub=sub).first()
        if not run: return Response({'detail':'Not found.'},status=404)
        if request.method=='DELETE':
            if run.status in ACTIVE: return Response({'detail':'Active run cannot be deleted.'},status=409)
            run.delete(); return Response(status=204)
        return Response(serialize(run,True))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def run_resume(request, run_id):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    with transaction.atomic():
        lock_queue()
        if not AgentRun.objects.filter(pk=run_id,owner_sub=sub).exists(): return Response({'detail':'Not found.'},status=404)
        if not research_enabled(): return Response({'detail':'Research is switched off.'},status=409)
        if queue_full(sub): return Response({'detail':'Agent queue full.'},status=429,headers={'Retry-After':'10'})
        run,accepted=resume_run(sub,run_id)
        return Response(serialize(run,True),status=202 if accepted else 409)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def run_cancel(request, run_id):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    try: run=cancel_run(sub,run_id)
    except AgentRun.DoesNotExist: return Response({'detail':'Not found.'},status=404)
    return Response(serialize(run,True))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def approval_decision(request, run_id, approval_id):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    data=request.data
    if type(data) is not dict or set(data)!={'decision'} or data['decision'] not in ('approve','reject'):
        return Response({'detail':'Invalid decision.'},status=400)
    with transaction.atomic():
        run=AgentRun.objects.select_for_update().filter(pk=run_id,owner_sub=sub).first()
        if not run: return Response({'detail':'Not found.'},status=404)
        a=run.approvals.filter(pk=approval_id).first()
        if not a: return Response({'detail':'Not found.'},status=404)
        status=approvals.decide(run,a,data['decision'])
        return Response(serialize(run,True),status=status)
