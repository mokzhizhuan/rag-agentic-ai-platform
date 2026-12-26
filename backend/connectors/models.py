"""Read-only connections to administrator-approved sources. No credentials or server paths are stored here."""
from uuid import uuid4

from django.db import models
from django.db.models import Q
from core.operational_log import trace_id


class Connection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4)
    owner_sub = models.CharField(max_length=120, db_index=True)
    source = models.CharField(max_length=60)              # ID from RAG_SOURCES.
    selection = models.JSONField(default=list)            # Chosen files, or folders ending in "/".
    listing = models.JSONField(default=dict)              # Provider cursor from the last complete sync.
    owner_roles = models.JSONField(default=list)          # Roles in the owner's latest request, for background work.
    confirmed_at = models.DateTimeField(null=True)        # Last complete listing that the source allowed.
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner_sub", "source"], name="unique_owner_source")]


class SyncRun(models.Model):
    """queued -> running -> completed, partial, failed or cancelled. A lost worker's lease runs out and the run continues."""
    id = models.UUIDField(primary_key=True, default=uuid4)
    connection = models.ForeignKey(Connection, related_name="runs", on_delete=models.CASCADE)
    status = models.CharField(max_length=10, default="queued")
    trace = models.CharField(max_length=32, default=trace_id, blank=True, editable=False)  # Correlation ID of the request that started it.
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    lease = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    cancel_requested = models.BooleanField(default=False)
    error_code = models.CharField(max_length=30, blank=True)
    counts = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["connection"], condition=Q(status__in=("queued", "running")), name="one_active_sync")]
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="connectors_sync_queue_idx")]


class SourceItem(models.Model):
    """One file of a source. The external ID stays the same until the file is renamed."""
    connection = models.ForeignKey(Connection, related_name="items", on_delete=models.CASCADE)
    external_id = models.CharField(max_length=500)
    version = models.CharField(max_length=120)
    content_hash = models.CharField(max_length=64, blank=True)
    # current, failed, duplicate, excluded (deleted here by the owner), deleted (gone at the source) or removed (deselected)
    state = models.CharField(max_length=10, default="current")
    error_code = models.CharField(max_length=30, blank=True)
    document = models.OneToOneField("knowledge.KnowledgeDocument", null=True, related_name="source_item", on_delete=models.SET_NULL)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["connection", "external_id"], name="unique_source_item")]
