"""Durable request admission counters; no request bodies or raw identities."""
from django.db import models


class QuotaCounter(models.Model):
    owner_key = models.CharField(max_length=64)
    scope = models.CharField(max_length=32)
    window_start = models.BigIntegerField()
    hits = models.PositiveIntegerField()
    updated_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = 'core_quota_counter'
        constraints = [models.UniqueConstraint(fields=['owner_key', 'scope'], name='quota_owner_scope_unique')]
