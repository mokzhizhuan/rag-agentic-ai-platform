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


class AccessGrant(models.Model):
    """The roles a person proved with their latest sign-in, for work that runs without them. No name or email."""
    subject = models.CharField(max_length=120, primary_key=True)
    roles = models.JSONField(default=list)
    token_issued_at = models.BigIntegerField(default=0)
    confirmed_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True)
