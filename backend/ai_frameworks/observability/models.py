from django.db import models

class Execution(models.Model):
    owner_sub = models.CharField(max_length=120, db_index=True)
    source = models.CharField(max_length=12)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField()
    metadata = models.JSONField(default=dict)
    nodes = models.JSONField(default=list)
    export_state = models.CharField(max_length=12, default="local")
    trace_id = models.CharField(max_length=36, blank=True)
    attempted_at = models.DateTimeField(null=True, db_index=True)


class ExecutionExport(models.Model):
    execution = models.ForeignKey(Execution, on_delete=models.PROTECT, related_name="exports")
    provider = models.CharField(max_length=12, choices=[("langsmith", "LangSmith"), ("langfuse", "Langfuse")])
    export_state = models.CharField(max_length=12, default="pending")
    trace_id = models.CharField(max_length=36, blank=True)
    attempted_at = models.DateTimeField(null=True, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["execution", "provider"], name="unique_execution_export_provider")]
        indexes = [models.Index(fields=["provider", "attempted_at"], name="obs_export_provider_time_idx")]
