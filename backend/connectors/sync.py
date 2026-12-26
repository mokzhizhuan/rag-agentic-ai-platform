"""Copies selected files from a source into the owner's library, a file at a time.

PostgreSQL is the queue. Every finished file is saved with its version, so a run that is
retried, or taken over after its worker disappeared, continues where it stopped.
"""
import hashlib
import logging
import os
from datetime import timedelta
from pathlib import Path
from time import monotonic
from uuid import uuid4

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from core import access as core_access
from core.operational_log import correlation
from knowledge.ingest import ingest_document
from knowledge.models import KnowledgeDocument, KnowledgeGraphIndex, KnowledgeMention

from . import access, sources
from .models import Connection, SourceItem, SyncRun
from .providers import MAX_FILE, SourceError, connect

log = logging.getLogger(__name__)
LEASE, MAX_ATTEMPTS = timedelta(minutes=5), 5
TURN = 240    # Seconds before a long sync lets other background work go first.
ACTIVE = ("queued", "running")


class Pause(Exception):
    """This turn is over; the run goes back to the queue and continues with the next file."""


class Lost(Exception):
    """Another worker owns this run now, or it was cancelled."""


def enqueue(connection):
    """The active run, or a new one. Asking twice never starts two."""
    active = connection.runs.filter(status__in=ACTIVE).first()
    if active:
        return active
    try:
        with transaction.atomic():
            return SyncRun.objects.create(connection=connection, next_attempt_at=timezone.now())
    except IntegrityError:
        return connection.runs.get(status__in=ACTIVE)


def cancel(connection):
    now = timezone.now()
    connection.runs.filter(status="queued").update(status="cancelled", finished_at=now, cancel_requested=True)
    connection.runs.filter(status="running").update(cancel_requested=True)


def claim():
    now = timezone.now()
    with transaction.atomic():
        run = SyncRun.objects.select_for_update(skip_locked=True).filter(
            Q(status="queued", next_attempt_at__lte=now) | Q(status="running", lease_until__lt=now)).order_by("next_attempt_at").first()
        if run is None:
            return None
        if run.attempts >= MAX_ATTEMPTS:
            run.status, run.error_code, run.finished_at = "failed", run.error_code or "worker_lost", now
            run.save()
            return claim()
        run.status, run.attempts, run.lease, run.lease_until = "running", run.attempts + 1, uuid4(), now + LEASE
        run.save()
        return run


def alive(run):
    """Extend the lease, and stop when it was lost or a stop was requested."""
    if not SyncRun.objects.filter(pk=run.pk, lease=run.lease, status="running").update(lease_until=timezone.now() + LEASE):
        raise Lost("lost")
    if SyncRun.objects.filter(pk=run.pk, cancel_requested=True).exists():
        raise Lost("cancelled")


def finish(run, status, code=""):
    SyncRun.objects.filter(pk=run.pk, lease=run.lease).update(
        status=status, error_code=code, counts=run.counts, finished_at=timezone.now(), lease=None, lease_until=None)


def due():
    """Queue the connection that has waited longest for its regular sync."""
    minutes = int(os.getenv("RAG_SOURCE_SYNC_MINUTES", "60"))
    if minutes <= 0:
        return
    recent = SyncRun.objects.filter(connection=OuterRef("pk"), created_at__gt=timezone.now() - timedelta(minutes=minutes))
    active = SyncRun.objects.filter(connection=OuterRef("pk"), status__in=ACTIVE)
    waiting = Connection.objects.exclude(selection=[]).exclude(Exists(recent)).exclude(Exists(active)).order_by("confirmed_at").first()
    if waiting:
        enqueue(waiting)


def process_one():
    """Work on one waiting run. Returns whether there was one."""
    run = claim()
    if run is None:
        due()
        run = claim()
    if run is None:
        return False
    run.counts = {k: v for k, v in run.counts.items() if k in ("added", "updated", "renamed", "removed")}
    try:
        with correlation(run.trace):
            perform(run)
    except Pause:
        SyncRun.objects.filter(pk=run.pk, lease=run.lease).update(
            status="queued", counts=run.counts, attempts=0, lease=None, lease_until=None, next_attempt_at=timezone.now())
    except Lost as reason:
        if str(reason) == "cancelled":
            finish(run, "cancelled")
    except SourceError as error:
        if error.denied:
            access.withdraw(run.connection)
        if error.retry and run.attempts < MAX_ATTEMPTS:
            wait = max(error.wait or 0, 30 * 2 ** (run.attempts - 1))
            SyncRun.objects.filter(pk=run.pk, lease=run.lease).update(
                status="queued", error_code=error.code, counts=run.counts, lease=None, lease_until=None,
                next_attempt_at=timezone.now() + timedelta(seconds=wait))
        else:
            finish(run, "failed", error.code)
    except Exception as error:
        log.error("Source sync %s failed: %s", run.pk, type(error).__name__)
        finish(run, "failed", "sync_failed")
    return True


def chosen(connection, entry_id):
    return any(entry_id == s or s.endswith("/") and entry_id.startswith(s) for s in connection.selection)


def perform(run):
    connection, until = run.connection, monotonic() + TURN
    source = sources.load().get(connection.source)
    if source is None or not sources.permitted(source, connection.owner_sub, connection.owner_roles):
        access.withdraw(connection)
        return finish(run, "failed", "not_allowed")
    if core_access.problem(connection.owner_sub, "knowledge.write"):
        access.withdraw(connection)
        return finish(run, "failed", "access_revoked")
    provider = connect(source)
    items = {i.external_id: i for i in connection.items.select_related("document")}
    settled = all(i.state in ("current", "duplicate", "excluded", "deleted", "removed") for i in items.values())
    withdrawn = any(i.document and i.document.status == "withdrawn" for i in items.values())
    listing = provider.list(connection.listing if settled and not withdrawn else {})
    count = lambda name: run.counts.__setitem__(name, run.counts.get(name, 0) + 1)
    if listing.unchanged:
        Connection.objects.filter(pk=connection.pk).update(confirmed_at=timezone.now())
        return finish(run, "completed")
    known = {e.id for e in listing.entries}
    live = [i for i in items.values() if i.state in ("current", "failed", "duplicate")]
    # A folder that is suddenly empty is far more often a missing mount than a mass deletion.
    complete = listing.complete and not (live and not listing.entries)
    for entry in listing.entries:
        if not chosen(connection, entry.id):
            continue
        alive(run)
        if monotonic() > until:
            raise Pause
        item = items.get(entry.id)
        if item and item.state == "excluded" or item and item.version == entry.version and (
                item.state == "duplicate" or item.state == "current" and item.document and item.document.status == "ready"):
            count("unchanged")
            continue
        if item and item.state == "current" and item.document is None:
            item.state = "excluded"  # The owner deleted this document here; it does not come back by itself.
            item.save()
            count("unchanged")
            continue
        try:
            binary = provider.read(entry)
            if len(binary) > MAX_FILE:
                raise SourceError("file_too_large")
        except SourceError as error:
            if error.retry or error.denied:
                raise
            SourceItem.objects.update_or_create(connection=connection, external_id=entry.id,
                                                defaults=dict(version=entry.version, state="failed", error_code=error.code))
            count("failed")
            continue
        digest = hashlib.sha256(binary).hexdigest()
        if item is None and complete:
            item = next((i for i in items.values() if i.content_hash == digest and i.external_id not in known and i.state == "current" and i.document), None)
            if item:  # Renamed or moved: keep the document and its passages.
                del items[item.external_id]
                item.external_id, item.version = entry.id, entry.version
                item.document.filename = Path(entry.id).name[:255]
                with transaction.atomic():
                    item.document.save(update_fields=["filename"])
                    item.save()
                items[entry.id] = item
                count("renamed")
                if item.document.status == "ready":
                    continue
        count(store(connection, item, entry, binary, digest))
    if complete:
        for item in items.values():
            gone = item.external_id not in known
            if item.state in ("current", "failed", "duplicate") and (gone or not chosen(connection, item.external_id)):
                alive(run)
                forget(item, "deleted" if gone else "removed")
                count("removed")
        Connection.objects.filter(pk=connection.pk).update(confirmed_at=timezone.now(), listing=listing.state if not run.counts.get("failed") else {})
    finish(run, "completed" if complete and not run.counts.get("failed") else "partial",
           "" if complete else "listing_incomplete" if not listing.complete else "source_looks_empty")


def store(connection, item, entry, binary, digest):
    """Add or replace one document. A failed replacement keeps the previous version searchable."""
    from core.quotas import check_ingestion
    from knowledge.views import _matching_document, _validate_uploaded_binary
    item = item or SourceItem(connection=connection, external_id=entry.id)
    old = item.document
    item.version, item.error_code = entry.version, ""
    if old and item.content_hash == digest and old.chunk_count:
        KnowledgeDocument.objects.filter(pk=old.pk, status="withdrawn").update(status="ready")
        item.state = "current"
        item.save()
        return "unchanged"
    name = Path(entry.id).name[:255]
    if _validate_uploaded_binary(name, binary):
        return fail(item, "file_not_readable")
    if old is None and _matching_document(connection.owner_sub, binary):
        item.state, item.content_hash = "duplicate", digest
        item.save()
        return "duplicate"
    created = None
    try:
        with transaction.atomic():
            check_ingestion(connection.owner_sub, len(binary))
            document = old or KnowledgeDocument(owner_sub=connection.owner_sub)
            previous = document.file.name if old else ""
            storage = document.file.storage
            document.filename, document.byte_size, document.status = name, len(binary), "processing"
            document.file.save(name, ContentFile(binary), save=False)
            created = document.file.name
            document.save()
            if old:
                KnowledgeMention.objects.filter(document=old).delete()
                KnowledgeGraphIndex.objects.filter(document=old).delete()
                old.chunks.all().delete()
            ingest_document(document, binary)
            item.document, item.content_hash, item.state = document, digest, "current"
            item.save()
            if previous:
                transaction.on_commit(lambda: storage.delete(previous))
        return "updated" if old else "added"
    except Exception as error:
        if created:
            KnowledgeDocument._meta.get_field("file").storage.delete(created)
        code = "quota_reached" if type(error).__name__ in ("Throttled", "StorageQuotaExceeded") else "file_not_indexed"
        item = SourceItem.objects.filter(connection=connection, external_id=entry.id).first() or SourceItem(connection=connection, external_id=entry.id)
        item.version = entry.version
        return fail(item, code)


def fail(item, code):
    item.state, item.error_code = "failed", code
    item.save()
    return "failed"


def forget(item, state):
    """Remove a document whose file is confirmed to be gone or no longer chosen; keep a record that it was."""
    document = item.document
    with transaction.atomic():
        item.document, item.state, item.error_code = None, state, ""
        item.save()
        if document:
            storage, name = document.file.storage, document.file.name
            document.delete()
            if name:
                transaction.on_commit(lambda: storage.delete(name))
