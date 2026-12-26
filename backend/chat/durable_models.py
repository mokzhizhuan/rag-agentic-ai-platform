"""Private durable agent runs; never exported as tracing metadata."""
from uuid import uuid4
from django.db import models
from core.operational_log import trace_id


class AgentRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner_sub = models.CharField(max_length=120, db_index=True)
    request_id = models.UUIDField()
    trace = models.CharField(max_length=32, default=trace_id, blank=True, editable=False)  # Correlation ID of the request that started it.
    objective = models.CharField(max_length=1500)
    mode = models.CharField(max_length=16, default="single", choices=[("single", "Single"), ("multi", "Multi"), ("research", "Research")])
    status = models.CharField(max_length=24, default='queued', db_index=True)
    approval_policy = models.CharField(max_length=16, default='automatic', choices=[('automatic','Automatic'),('manual','Manual')])
    cancel_requested = models.BooleanField(default=False)
    checkpoint = models.JSONField(default=dict)
    next_node = models.CharField(max_length=32, default='initialize')
    in_flight = models.BooleanField(default=False)
    lease = models.UUIDField(null=True)          # The worker allowed to write. A new claim replaces it, so a lost worker that comes back cannot.
    retry_at = models.DateTimeField(null=True)   # A queued run waits until then after a service was away.
    answer = models.TextField(blank=True)
    sources = models.JSONField(default=list)
    error_code = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        indexes = [
            models.Index(fields=['status', 'created_at'], name='agent_status_created_idx'),
            models.Index(fields=['owner_sub', 'status'], name='agent_owner_status_idx'),
            models.Index(fields=['owner_sub', '-created_at'], name='agent_owner_created_idx'),
        ]
        constraints = [models.UniqueConstraint(fields=['owner_sub','request_id'], name='agent_run_owner_request_uniq')]


class AgentEvent(models.Model):
    run = models.ForeignKey(AgentRun, on_delete=models.CASCADE, related_name='events')
    sequence = models.PositiveIntegerField()
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sequence']
        constraints = [models.UniqueConstraint(fields=['run','sequence'], name='agent_event_sequence_uniq')]


class AgentApproval(models.Model):
    """Private, one-operation authorization; all writers lock the parent run first."""
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    run = models.ForeignKey(AgentRun, on_delete=models.CASCADE, related_name='approvals')
    tool = models.CharField(max_length=32)
    arguments = models.JSONField(default=dict)
    checkpoint_digest = models.CharField(max_length=64)
    transport = models.CharField(max_length=8)
    status = models.CharField(max_length=16, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True)
    consumed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['run'], condition=models.Q(status__in=['pending','approved']), name='agent_one_open_approval')]
