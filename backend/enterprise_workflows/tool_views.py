from django.db import transaction
from rest_framework.response import Response

from . import tool_requests as service
from .mcp_tools.catalog import TOOLS, version
from .models import ToolRequest
from .views import endpoint, error, uuid4_key

MESSAGES = {
    "tool_not_allowed": "You are not allowed to use this tool.",
    "request_id_used": "This request ID was already used for something else.",
    "too_many_open": "Too many open tool requests. Finish one first.",
    "history_full": "Tool history is full. Delete a finished request.",
    "approver_not_allowed": "Someone else must approve this request.",
    "already_decided": "This request was already decided.",
    "request_expired": "This request expired. Create a new one.",
    "request_changed": "This request changed after it was shown. Nothing was done.",
    "nothing_to_check": "There is nothing to check for this request.",
}


def refused(problem):
    return Response({"detail": MESSAGES[problem.code], "code": problem.code}, status=problem.status)


def data(row, person, roles):
    waiting = row.status == "pending"
    draft = getattr(row, "draft", None) if row.owner_sub == person else None
    return {"id": str(row.pk), "tool": row.tool, "tool_version": row.tool_version, "arguments": row.arguments,
            "digest": row.digest, "status": row.status, "error_code": row.error_code, "mine": row.owner_sub == person,
            "can_decide": waiting and service.may_approve(row, person, roles), "writes": row.tool in TOOLS and TOOLS[row.tool].writes,
            "created_at": row.created_at.isoformat(), "expires_at": row.expires_at.isoformat(),
            "result": row.result if row.owner_sub == person else None, "exchange": row.exchange, "events": row.events,
            "draft": draft and {"title": draft.title, "body": draft.body},
            "can_check": row.owner_sub == person and row.status in ("uncertain", "running")}


def _roles(request):
    return getattr(request.user, "roles", []) or []


@endpoint(["GET"])
def tools(request, sub):
    roles, rules = _roles(request), service.grants()
    rows = list(ToolRequest.objects.filter(owner_sub=sub).select_related("draft").order_by("-created_at")[:20])
    if service.approvers():
        others = ToolRequest.objects.filter(status="pending").exclude(owner_sub=sub).order_by("-created_at")[:20]
        rows = [r for r in others if service.may_approve(r, sub, roles)] + rows
    return Response({"enabled": bool(rules), "separate_approver": bool(service.approvers()),
                     "tools": [{"name": n, "version": version(n), "description": TOOLS[n].description, "writes": TOOLS[n].writes}
                               for n in TOOLS if service.allowed(n, sub, roles)],
                     "requests": [data(r, sub, roles) for r in rows]})


@endpoint(["POST"])
def requests(request, sub):
    body = request.data
    try:
        if type(body) is not dict or set(body) != {"request_id", "tool", "arguments"} or type(body["tool"]) is not str:
            raise ValueError
        row, new = service.create(sub, _roles(request), uuid4_key(body["request_id"]), body["tool"], body["arguments"])
    except ValueError:
        return error("Invalid tool request. Passwords and keys are not accepted.")
    except service.Refused as problem:
        return refused(problem)
    if new and row.status == "approved":
        row = service.run(row.pk)
    return Response(data(row, sub, _roles(request)), status=201 if new else 200)


def _visible(request_id, sub, roles):
    row = ToolRequest.objects.filter(pk=request_id).first()
    return row if row is not None and (row.owner_sub == sub or service.may_approve(row, sub, roles)) else None


@endpoint(["POST"])
def decision(request, sub, request_id):
    roles, body = _roles(request), request.data
    if type(body) is not dict or set(body) != {"decision", "digest"} or body["decision"] not in ("approve", "reject"):
        return error()
    if _visible(request_id, sub, roles) is None:
        return error("Not found.", 404)
    try:
        row = service.decide(request_id, sub, roles, body["decision"], body["digest"])
    except service.Refused as problem:
        return refused(problem)
    if row.status == "approved":
        row = service.run(row.pk, roles)
    return Response(data(row, sub, roles))


@endpoint(["POST"])
def reconcile(request, sub, request_id):
    try:
        row = service.reconcile(request_id, sub)
    except ToolRequest.DoesNotExist:
        return error("Not found.", 404)
    except service.Refused as problem:
        return refused(problem)
    return Response(data(row, sub, _roles(request)))


@endpoint(["DELETE"])
def detail(request, sub, request_id):
    with transaction.atomic():
        row = ToolRequest.objects.select_for_update().filter(pk=request_id, owner_sub=sub).first()
        if row is None:
            return error("Not found.", 404)
        service._expire(row)
        if row.status in ("approved", "running", "uncertain"):
            return error("Check this request before deleting it.", 409)
        row.delete()
    return Response(status=204)
