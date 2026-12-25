"""Who may use which tool, what was approved, and running it at most once.

RAG_MCP_TOOLS lists the tools and who may use them; empty means the feature is off:
    library_overview=*;create_draft=rag-user|user:<subject>
RAG_MCP_APPROVERS lists who approves writes (same syntax, without a tool name). Empty means people approve
their own requests; when set, nobody may approve their own.
"""
import os
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from core.operational_log import emit

from .mcp_tools.catalog import TOOLS, clean_arguments, digest, version
from .models import ToolRequest

TTL = timedelta(minutes=15)
STALE = timedelta(seconds=60)
MAX_OPEN, MAX_HISTORY = 5, 100
OPEN = ("pending", "approved", "running")


class Refused(Exception):
    def __init__(self, code, status=409):
        super().__init__(code)
        self.code, self.status = code, status


def _names(value):
    return {n.strip() for n in value.split("|") if n.strip()}


def grants():
    rules = {}
    for part in os.getenv("RAG_MCP_TOOLS", "").split(";"):
        name, _, who = part.partition("=")
        if name.strip() in TOOLS:
            rules[name.strip()] = _names(who)
    return rules


def _matches(names, owner, roles):
    return "*" in names or f"user:{owner}" in names or bool(names & set(roles))


def allowed(tool, owner, roles):
    return _matches(grants().get(tool, set()), owner, roles)


def approvers():
    return _names(os.getenv("RAG_MCP_APPROVERS", ""))


def may_approve(row, person, roles):
    names = approvers()
    return person != row.owner_sub and _matches(names, person, roles) if names else person == row.owner_sub


def request_digest(row):
    return digest([str(row.pk), row.owner_sub, row.tool, row.tool_version, row.arguments, row.expires_at.isoformat()])


def decision_digest(row):
    return digest([row.digest, row.decided_by, row.decided_at.isoformat()])


def _event(row, status, **extra):
    # Names, digests and times only. Arguments, results and identities stay out of the trail and the log.
    row.events = [*row.events, {"status": status, "at": timezone.now().isoformat(), **extra}][-20:]


def _finish(row, status, code=""):
    row.status, row.error_code, row.finished_at = status, code, timezone.now()
    _event(row, status, **({"code": code} if code else {}))
    row.save()


def _expire(row):
    if row.status in ("pending", "approved") and row.expires_at <= timezone.now():
        _finish(row, "expired", "request_expired")
        return True
    return False


def create(owner, roles, request_id, tool, arguments):
    """Store the request. A repeated request ID returns the first one, or is refused if anything differs."""
    if not allowed(tool, owner, roles):
        raise Refused("tool_not_allowed", 403)
    arguments = clean_arguments(tool, arguments)
    for row in ToolRequest.objects.filter(owner_sub=owner, status__in=("pending", "approved"), expires_at__lte=timezone.now()):
        with transaction.atomic():
            _expire(ToolRequest.objects.select_for_update().get(pk=row.pk))
    with transaction.atomic():
        existing = ToolRequest.objects.filter(pk=request_id).first()
        if existing is not None:
            if (existing.owner_sub, existing.tool, existing.arguments) != (owner, tool, arguments):
                raise Refused("request_id_used")
            return existing, False
        mine = ToolRequest.objects.filter(owner_sub=owner)
        if mine.filter(status__in=OPEN).count() >= MAX_OPEN:
            raise Refused("too_many_open", 429)
        if mine.count() >= MAX_HISTORY:
            raise Refused("history_full", 429)
        row = ToolRequest(pk=request_id, owner_sub=owner, owner_roles=sorted(set(roles) & grants()[tool]), tool=tool,
                          tool_version=version(tool), arguments=arguments, expires_at=timezone.now() + TTL)
        row.digest = request_digest(row)
        if not TOOLS[tool].writes:
            row.status = "approved"  # reading your own data needs no approval
        _event(row, "requested", digest=row.digest[:12])
        try:
            with transaction.atomic():
                row.save(force_insert=True)
        except IntegrityError:
            raise Refused("request_id_used") from None
    return row, True


def _locked(request_id):
    return ToolRequest.objects.select_for_update().get(pk=request_id)


def decide(request_id, person, roles, decision, seen_digest):
    with transaction.atomic():
        row = _locked(request_id)
        if not may_approve(row, person, roles):
            raise Refused("approver_not_allowed", 403)
        if row.status != "pending":
            raise Refused("already_decided")
        # Saved before returning, so the refusal is raised after this block commits.
        expired = _expire(row)
        if not expired:
            if seen_digest != row.digest or request_digest(row) != row.digest:
                raise Refused("request_changed")
            row.decided_by, row.decided_at = person, timezone.now()
            row.approval_digest = decision_digest(row)
            if decision == "reject":
                _finish(row, "rejected")
            else:
                row.status = "approved"
                _event(row, "approved", by="owner" if person == row.owner_sub else "approver")
                row.save()
    if expired:
        raise Refused("request_expired")
    return row


def _problem(row, approver_roles):
    """Everything that must still hold at the moment the tool runs."""
    if row.tool not in TOOLS or row.tool_version != version(row.tool):
        return "tool_changed"
    if request_digest(row) != row.digest:
        return "request_changed"
    if not allowed(row.tool, row.owner_sub, row.owner_roles):
        return "tool_not_allowed"
    if TOOLS[row.tool].writes and (not row.decided_by or row.decided_at is None
                                   or decision_digest(row) != row.approval_digest
                                   or not may_approve(row, row.decided_by, approver_roles)):
        return "approval_invalid"
    return ""


def run(request_id, approver_roles=()):
    """Run an approved request once. Only the caller that moves it to ``running`` calls the tool."""
    from .mcp_tools import client
    with transaction.atomic():
        row = _locked(request_id)
        if row.status != "approved" or _expire(row):
            return row
        problem = _problem(row, approver_roles)
        if problem:
            _finish(row, "failed", problem)
            return row
        row.status, row.started_at = "running", timezone.now()
        _event(row, "running")
        row.save()
    # shortcut: runs inside the web request (20 s limit); move to Celery if slower tools are added.
    result, exchange, error = None, {}, None
    try:
        result, exchange = client.call_tool(row.tool, row.arguments, row.owner_sub, row.pk)
    except client.ToolError as caught:
        error = caught
    with transaction.atomic():
        row = _locked(request_id)
        if row.status == "running":  # otherwise reconciliation has already settled it
            if error is None:
                row.result, row.exchange = result, exchange
                _finish(row, "completed")
            else:
                uncertain = error.sent and TOOLS[row.tool].writes
                _finish(row, "uncertain" if uncertain else "failed", error.code)
    elapsed = (row.finished_at - row.started_at).total_seconds() * 1000
    emit("tool.completed", tool=row.tool, outcome={"completed": "success"}.get(row.status, "error"), duration_ms=round(elapsed, 1))
    return row


def reconcile(request_id, owner):
    """Find out what an unclear call did. The tool takes the same lock, so it cannot act after this answer."""
    with transaction.atomic():
        row = _locked(request_id)
        if row.owner_sub != owner:
            raise ToolRequest.DoesNotExist
        stuck = row.status == "running" and row.started_at < timezone.now() - STALE
        if row.status != "uncertain" and not stuck:
            raise Refused("nothing_to_check")
        draft = getattr(row, "draft", None)
        if draft is not None:
            row.result = {"draft_id": draft.pk, "created": True}
            _finish(row, "completed")
        else:
            _finish(row, "failed", "not_applied")
    return row
