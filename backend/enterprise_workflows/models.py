from uuid import uuid4
from django.db import models


class Workflow(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner_sub = models.CharField(max_length=120, db_index=True)
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)


class WorkflowVersion(models.Model):
    workflow = models.ForeignKey(Workflow, on_delete=models.CASCADE, related_name='versions')
    number = models.PositiveIntegerField()
    definition = models.JSONField()
    published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['workflow', 'number'], name='workflow_version_unique')]


class WorkflowRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner_sub = models.CharField(max_length=120, db_index=True)
    version = models.ForeignKey(WorkflowVersion, on_delete=models.PROTECT, related_name='runs')
    request_id = models.UUIDField()
    definition = models.JSONField()
    inputs = models.JSONField()
    status = models.CharField(max_length=24, default='queued', db_index=True)
    cursor = models.PositiveIntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    evidence = models.JSONField(default=list)
    answer = models.TextField(blank=True)
    evaluation = models.JSONField(default=dict)
    events = models.JSONField(default=list)
    approval = models.JSONField(default=dict)
    approval_binding = models.JSONField(default=dict)
    execution_binding = models.JSONField(default=dict)
    provenance = models.JSONField(default=dict)
    tool_results = models.JSONField(default=list)
    error_code = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['owner_sub', 'request_id'], name='workflow_owner_request_unique')]
        indexes = [models.Index(fields=['status', 'created_at'], name='workflow_status_created_idx'), models.Index(fields=['owner_sub', '-created_at'], name='workflow_owner_created_idx')]


class WorkflowArtifact(models.Model):
    """Bounded private bytes, published only via authenticated workflow routes."""
    run = models.OneToOneField(WorkflowRun, on_delete=models.CASCADE, related_name='workflow_artifact')
    job = models.OneToOneField('artifacts.GenerationJob', on_delete=models.PROTECT, related_name='workflow_artifact')
    format = models.CharField(max_length=12)
    source_digest = models.CharField(max_length=64)
    payload = models.BinaryField(null=True, blank=True, editable=False)
    sha256 = models.CharField(max_length=64, blank=True)
    byte_size = models.PositiveIntegerField(default=0)
