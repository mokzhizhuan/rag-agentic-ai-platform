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
