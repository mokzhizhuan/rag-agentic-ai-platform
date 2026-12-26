"""Connections of the signed-in person. Server paths, addresses and credentials are never returned."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import access, sources, sync
from .models import Connection
from .providers import SourceError, connect

SHOWN = 500


def _configured(user):
    try:
        return sources.usable(user.sub, user.roles)
    except ValueError:
        return {}


def _run(run):
    return run and dict(id=str(run.pk), status=run.status, attempts=run.attempts, error_code=run.error_code, counts=run.counts,
                        cancel_requested=run.cancel_requested, created_at=run.created_at.isoformat(),
                        next_attempt_at=run.next_attempt_at.isoformat() if run.status == "queued" and run.attempts else None,
                        finished_at=run.finished_at and run.finished_at.isoformat())


def _serialize(connection, available):
    source = available.get(connection.source)
    items = [dict(name=i.external_id, state="withdrawn" if i.document and i.document.status == "withdrawn" else i.state, error_code=i.error_code,
                  document_id=i.document_id, synced_at=i.synced_at.isoformat())
             for i in connection.items.select_related("document").order_by("external_id")[:SHOWN]]
    good = connection.runs.filter(status__in=("completed", "partial")).order_by("-finished_at").first()
    return dict(id=str(connection.pk), source=connection.source, name=source["name"] if source else connection.source, kind=source["kind"] if source else "",
                allowed=source is not None, selection=connection.selection, items=items, item_count=connection.items.count(),
                run=_run(connection.runs.order_by("-created_at").first()), last_success=good and good.finished_at.isoformat(),
                confirmed_at=connection.confirmed_at and connection.confirmed_at.isoformat())


def _mine(request, connection_id):
    return Connection.objects.filter(pk=connection_id, owner_sub=request.user.sub).first()


def _missing():
    return Response({"detail": "Not found"}, status=404)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def connections(request):
    available = _configured(request.user)
    if request.method == "POST":
        source = request.data.get("source") if isinstance(request.data, dict) else None
        if not isinstance(source, str) or source not in available:
            return Response({"detail": "Choose one of the listed sources."}, status=400)
        made, _ = Connection.objects.get_or_create(owner_sub=request.user.sub, source=source,
                                                   defaults=dict(owner_roles=sorted(request.user.roles)))
        return Response(_serialize(made, available), status=201)
    mine = list(Connection.objects.filter(owner_sub=request.user.sub).order_by("created_at"))
    used = {c.source for c in mine}
    return Response({"available": [dict(id=k, name=s["name"], kind=s["kind"]) for k, s in available.items() if k not in used],
                     "connections": [_serialize(c, available) for c in mine], "max_age_hours": access.max_age().total_seconds() / 3600})


@api_view(["GET", "PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def connection_detail(request, connection_id):
    connection, available = _mine(request, connection_id), _configured(request.user)
    if connection is None:
        return _missing()
    if request.method == "PUT":
        chosen = request.data.get("selection") if isinstance(request.data, dict) else None
        if (not isinstance(chosen, list) or len(chosen) > 200 or not all(isinstance(s, str) and 1 <= len(s) <= 500 for s in chosen)
                or any(p in ("..", ".") for s in chosen for p in s.split("/")) or any(s.startswith("/") for s in chosen)):
            return Response({"detail": "Choose at most 200 listed files or folders."}, status=400)
        connection.selection = sorted(set(chosen))
        connection.listing = {}
        connection.save(update_fields=["selection", "listing"])
        sync.enqueue(connection)
    elif request.method == "DELETE":
        # Deleting documents is the owner's explicit choice; there is no default.
        documents = request.query_params.get("documents")
        if documents not in ("keep", "delete"):
            return Response({"detail": "Say whether to keep or delete the copied documents."}, status=400)
        sync.cancel(connection)
        if connection.runs.filter(status="running").exists():
            return Response({"detail": "A sync is stopping. Try again in a moment."}, status=409)
        if documents == "delete" or connection.source not in available:
            for item in connection.items.exclude(document=None).select_related("document"):
                sync.forget(item, "removed")
        connection.delete()
        return Response(status=204)
    return Response(_serialize(connection, available))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def files(request, connection_id):
    """What the source offers right now. Nothing is copied."""
    connection, available = _mine(request, connection_id), _configured(request.user)
    if connection is None or connection.source not in available:
        return _missing()
    try:
        listing = connect(available[connection.source]).list({})
    except SourceError as error:
        if error.denied:
            access.withdraw(connection)
        return Response({"detail": "The source could not be read.", "code": error.code}, status=502)
    return Response({"files": [dict(name=e.id, size=e.size) for e in listing.entries[:SHOWN]], "total": len(listing.entries), "complete": listing.complete})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def start_sync(request, connection_id):
    connection, available = _mine(request, connection_id), _configured(request.user)
    if connection is None or connection.source not in available:
        return _missing()
    if not connection.selection:
        return Response({"detail": "Choose files first."}, status=400)
    return Response(_run(sync.enqueue(connection)), status=202)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def stop_sync(request, connection_id):
    connection = _mine(request, connection_id)
    if connection is None:
        return _missing()
    sync.cancel(connection)
    return Response(_serialize(connection, _configured(request.user)))
