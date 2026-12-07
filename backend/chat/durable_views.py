from uuid import UUID
from django.db import transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from ai_frameworks.langgraph_agent.advanced.owner_context import resolve_owner_context, OwnerAccessDenied
from .durable_models import AgentRun
from .durable_execution import cancel_run, ACTIVE


def owner(request):
    return resolve_owner_context(request.user,owns_conversation=lambda *_:False).owner_sub


def serialize(run, detail=False):
    result={'id':str(run.pk),'objective':run.objective,'mode':run.mode,'status':run.status,'cancel_requested':run.cancel_requested,'created_at':run.created_at.isoformat(),'error_code':run.error_code}
    if detail: result.update(answer=run.answer,sources=run.sources,events=list(run.events.values_list('payload',flat=True)[:40]))
    return result


@api_view(['GET','POST'])
@permission_classes([IsAuthenticated])
def runs(request):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    if request.method=='GET':
        return Response({'runs':[serialize(r) for r in AgentRun.objects.filter(owner_sub=sub).order_by('-created_at')[:50]]})
    data=request.data
    if type(data) is not dict or set(data) not in ({'objective','request_id'},{'objective','request_id','mode'}): return Response({'detail':'Invalid request.'},status=400)
    objective=data['objective']
    mode=data.get('mode','single')
    if mode not in ('single','multi'): return Response({'detail':'Invalid mode.'},status=400)
    try:
        key=UUID(data['request_id'])
        if key.version!=4 or not isinstance(objective,str) or not 2<=len(objective.strip())<=1500: raise ValueError()
    except (ValueError,TypeError,AttributeError): return Response({'detail':'Invalid request.'},status=400)
    with transaction.atomic():
        # Serialize enqueue across processes; bound outstanding work globally.
        from django.db import connection
        with connection.cursor() as cur: cur.execute('SELECT pg_advisory_xact_lock(%s,%s)',[1101003,2])
        run=AgentRun.objects.filter(owner_sub=sub,request_id=key).first()
        if run:
            if run.objective!=objective.strip() or run.mode!=mode: return Response({'detail':'Idempotency conflict.'},status=409)
            return Response(serialize(run,True))
        if AgentRun.objects.filter(status__in=ACTIVE).count()>=10 or AgentRun.objects.filter(owner_sub=sub,status__in=ACTIVE).count()>=2:
            return Response({'detail':'Agent queue full.'},status=429)
        run=AgentRun.objects.create(owner_sub=sub,request_id=key,objective=objective.strip(),mode=mode)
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
def run_cancel(request, run_id):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    try: run=cancel_run(sub,run_id)
    except AgentRun.DoesNotExist: return Response({'detail':'Not found.'},status=404)
    return Response(serialize(run,True))
