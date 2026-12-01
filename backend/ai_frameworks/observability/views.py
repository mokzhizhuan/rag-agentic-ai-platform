from datetime import timezone as utc_timezone
from django.db import transaction, connection
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .models import Execution
from .config import get_tracing_config, is_tracing_enabled
from .langsmith_tracer import submit_trace

DAILY_LIMIT = 20
MONTHLY_LIMIT = 500

@api_view(["GET"])
@permission_classes([IsAuthenticated])
def overview(request):
    qs = Execution.objects.filter(owner_sub=request.user.sub)
    rows = list(qs.order_by("-id")[:100].values("id", "source", "started_at", "metadata", "nodes", "export_state", "trace_id"))
    return Response({"config": get_tracing_config(), "runs": rows,
                     "daily_limit": DAILY_LIMIT, "monthly_limit": MONTHLY_LIMIT})

@api_view(["POST"])
@permission_classes([IsAuthenticated])
def export_run(request, pk):
    if not is_tracing_enabled():
        return Response({"detail": "Cloud export disabled by server configuration."}, status=403)
    if not get_tracing_config()["configured"]:
        return Response({"detail": "LangSmith key not configured."}, status=503)
    if request.data.get("confirm") is not True:
        return Response({"detail": "Explicit confirmation required."}, status=400)
    now = timezone.now()
    day = now.astimezone(utc_timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    with transaction.atomic():
        # Serialize quota reservations across all application workers/users.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [510500723])
        run = get_object_or_404(Execution.objects.select_for_update(), pk=pk, owner_sub=request.user.sub)
        if run.export_state != "local":
            return Response({"detail": "Export already attempted; no automatic retries."}, status=409)
        attempts = Execution.objects.filter(attempted_at__isnull=False)
        if attempts.filter(attempted_at__gte=day).count() >= DAILY_LIMIT or attempts.filter(attempted_at__gte=month).count() >= MONTHLY_LIMIT:
            return Response({"detail": "Application trace allowance exhausted."}, status=429)
        run.attempted_at = now
        run.export_state = "pending"
        run.save(update_fields=["attempted_at", "export_state"])
    # Reservation committed before network call. Never block chat on cloud I/O.
    try:
        trace_id = submit_trace({**run.metadata, "execution_path": run.nodes}, run.started_at, run.ended_at)
        if not trace_id:
            raise RuntimeError("Export disabled")
    except Exception:
        Execution.objects.filter(pk=pk).update(export_state="failed")
        return Response({"detail": "Cloud export failed or is uncertain; reservation retained."}, status=502)
    Execution.objects.filter(pk=pk).update(export_state="submitted", trace_id=trace_id)
    return Response({"trace_id": trace_id})
