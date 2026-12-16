"""Owner-scoped read-only local dashboards. No cloud export of agent details."""
from django.db.models import Prefetch
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from chat.durable_models import AgentRun, AgentEvent, AgentApproval
from chat.durable_views import owner
from ai_frameworks.langgraph_agent.advanced.owner_context import OwnerAccessDenied
from .agent_metrics import LIMIT, EVENT_LIMIT, APPROVAL_LIMIT, project_run, summarize
from .agent_evaluation import evaluate


def snapshot(sub, evaluation=False):
    fields=['id','mode','approval_policy','status','error_code','created_at','finished_at']
    if evaluation: fields += ['objective','answer','sources']
    # PostgreSQL windowed prefetch limits apply per parent in Django 5.2.
    # No checkpoint, raw tool args, owner identity, or source text is selected.
    events=AgentEvent.objects.only('run_id','sequence','payload').order_by('sequence')[:EVENT_LIMIT+1]
    approvals=AgentApproval.objects.only('run_id','tool','status','created_at','decided_at','consumed_at').order_by('created_at','pk')[:APPROVAL_LIMIT+1]
    runs=AgentRun.objects.filter(owner_sub=sub).only(*fields).order_by('-created_at','-pk').prefetch_related(
        Prefetch('events',queryset=events,to_attr='telemetry_events'),
        Prefetch('approvals',queryset=approvals,to_attr='telemetry_approvals'))[:LIMIT]
    return [(r,project_run(r,r.telemetry_events,r.telemetry_approvals)) for r in runs]


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def agents(request):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    if request.query_params: return Response({'detail':'Unsupported filter.'},status=400)
    rows=[row for _,row in snapshot(sub)]
    return Response({'schema':'durable-agent-metrics-v1','limit':LIMIT,'summary':summarize(rows),'runs':rows},headers={'Cache-Control':'no-store'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def agent_evaluation(request):
    try: sub=owner(request)
    except OwnerAccessDenied: return Response({'detail':'Agent access denied.'},status=403)
    if request.query_params: return Response({'detail':'Unsupported filter.'},status=400)
    pairs=snapshot(sub,evaluation=True)
    return Response({'limit':LIMIT,'sample_size':len(pairs),**evaluate(pairs)},headers={'Cache-Control':'no-store'})
