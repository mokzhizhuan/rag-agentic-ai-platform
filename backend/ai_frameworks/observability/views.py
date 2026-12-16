from datetime import timezone as utc_timezone
from django.db import transaction, connection
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .models import Execution, ExecutionExport
from .config import get_tracing_config, is_tracing_enabled
from .langfuse_config import get_langfuse_config, is_langfuse_enabled
from .langsmith_tracer import submit_trace
from .langfuse_tracer import submit_langfuse_trace
from .privacy import sanitize_metadata, sanitize_nodes

DAILY_LIMIT = 20
MONTHLY_LIMIT = 500
PROVIDERS = ("langsmith", "langfuse")


def windows(now):
    day = now.astimezone(utc_timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return day, day.replace(day=1)


def counts(provider, now):
    day, month = windows(now)
    qs = ExecutionExport.objects.filter(provider=provider, attempted_at__isnull=False)
    return {"daily_used": qs.filter(attempted_at__gte=day).count(),
            "monthly_used": qs.filter(attempted_at__gte=month).count(),
            "daily_limit": DAILY_LIMIT, "monthly_limit": MONTHLY_LIMIT}


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def overview(request):
    qs = Execution.objects.filter(owner_sub=request.user.sub)
    rows = list(qs.order_by("-id")[:100].values("id", "source", "started_at", "metadata", "nodes", "export_state", "trace_id"))
    exports = ExecutionExport.objects.filter(execution_id__in=[r["id"] for r in rows]).values("execution_id", "provider", "export_state", "trace_id")
    by_run = {r["id"]: {} for r in rows}
    for item in exports:
        by_run[item["execution_id"]][item["provider"]] = {"export_state": item["export_state"], "trace_id": item["trace_id"]}
    for row in rows:
        row["metadata"] = sanitize_metadata(row["metadata"])
        row["nodes"] = sanitize_nodes(row["nodes"])
        row["exports"] = {p: by_run[row["id"]].get(p, {"export_state": "local", "trace_id": ""}) for p in PROVIDERS}
    now = timezone.now()
    config = get_tracing_config()
    return Response({"config": config, "runs": rows, "daily_limit": DAILY_LIMIT, "monthly_limit": MONTHLY_LIMIT,
                     "providers": {"langsmith": {**config, **counts("langsmith", now)},
                                   "langfuse": {**get_langfuse_config(), **counts("langfuse", now)}}})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def export_run(request, pk, provider="langsmith"):
    if provider not in PROVIDERS:
        return Response({"detail": "Unknown observability provider."}, status=404)
    enabled, config, exporter = ((is_tracing_enabled, get_tracing_config, submit_trace) if provider == "langsmith"
                                 else (is_langfuse_enabled, get_langfuse_config, submit_langfuse_trace))
    if not enabled():
        return Response({"detail": "Cloud export disabled by server configuration."}, status=403)
    if not config()["configured"]:
        return Response({"detail": "Provider credentials not configured."}, status=503)
    if not isinstance(request.data, dict) or request.data.get("confirm") is not True:
        return Response({"detail": "Explicit confirmation required."}, status=400)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [510500723 if provider == "langsmith" else 510600723])
        run = get_object_or_404(Execution.objects.select_for_update(), pk=pk, owner_sub=request.user.sub)
        if ExecutionExport.objects.filter(execution=run, provider=provider).exists():
            return Response({"detail": "Export already attempted; no automatic retries."}, status=409)
        now = timezone.now()
        quota = counts(provider, now)
        if quota["daily_used"] >= DAILY_LIMIT or quota["monthly_used"] >= MONTHLY_LIMIT:
            return Response({"detail": "Application trace allowance exhausted."}, status=429)
        attempt = ExecutionExport.objects.create(execution=run, provider=provider, attempted_at=now)
        if provider == "langsmith":
            # Preserve legacy read compatibility; new table is authoritative.
            Execution.objects.filter(pk=pk).update(export_state="pending", attempted_at=now)
    try:
        trace_id = exporter(sanitize_metadata({**sanitize_metadata(run.metadata), "execution_path": sanitize_nodes(run.nodes)}), run.started_at, run.ended_at)
        if not trace_id:
            raise RuntimeError("Export disabled")
        state = "submitted"
    except Exception:
        trace_id, state = "", "failed"
    with transaction.atomic():
        ExecutionExport.objects.filter(pk=attempt.pk).update(export_state=state, trace_id=trace_id)
        if provider == "langsmith":
            Execution.objects.filter(pk=pk).update(export_state=state, trace_id=trace_id)
    if state == "failed":
        return Response({"detail": "Cloud export failed or is uncertain; reservation retained."}, status=502)
    return Response({"trace_id": trace_id, "provider": provider, "export_state": state})
