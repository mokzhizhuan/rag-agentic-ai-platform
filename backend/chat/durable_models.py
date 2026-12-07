"""Private durable agent runs; never exported as tracing metadata."""
from uuid import uuid4
from django.db import models


class AgentRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner_sub = models.CharField(max_length=120, db_index=True)
    request_id = models.UUIDField()
    objective = models.CharField(max_length=1500)
    mode = models.CharField(max_length=16, default="single", choices=[("single", "Single"), ("multi", "Multi")])
    status = models.CharField(max_length=16, default='queued', db_index=True)
    cancel_requested = models.BooleanField(default=False)
    checkpoint = models.JSONField(default=dict)
    next_node = models.CharField(max_length=32, default='initialize')
    in_flight = models.BooleanField(default=False)
    answer = models.TextField(blank=True)
    sources = models.JSONField(default=list)
    error_code = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_sub','request_id'], name='agent_run_owner_request_uniq')]


class AgentEvent(models.Model):
    run = models.ForeignKey(AgentRun, on_delete=models.CASCADE, related_name='events')
    sequence = models.PositiveIntegerField()
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sequence']
        constraints = [models.UniqueConstraint(fields=['run','sequence'], name='agent_event_sequence_uniq')]
