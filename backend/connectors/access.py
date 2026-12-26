"""Keeps documents from a source usable only while its owner may still read that source."""
import os
from datetime import timedelta

from django.utils import timezone

from core.authentication import current_roles
from knowledge.models import KnowledgeDocument

from . import sources
from .models import Connection


def max_age():
    hours = int(os.getenv("RAG_SOURCE_MAX_AGE_HOURS", "72"))
    if not 1 <= hours <= 24 * 90:
        raise ValueError("RAG_SOURCE_MAX_AGE_HOURS must be between 1 and 2160")
    return timedelta(hours=hours)


def withdraw(connection):
    """Every search, graph step, cache and answer reads only documents that are ready, so this ends access at once."""
    return KnowledgeDocument.objects.filter(source_item__connection=connection, status="ready").update(status="withdrawn")


def enforce(owner, roles=None):
    """Withdraw documents whose source is no longer allowed or was not confirmed recently. Unclear means no."""
    if roles is None and (asking := current_roles.get()) and asking[0] == owner:
        roles = asking[1]
    connections = list(Connection.objects.filter(owner_sub=owner))
    if not connections:
        return
    try:
        allowed = sources.load()
        oldest = timezone.now() - max_age()
    except ValueError:
        allowed, oldest = {}, None
    for connection in connections:
        if roles is not None and sorted(roles) != connection.owner_roles:
            connection.owner_roles = sorted(roles)
            connection.save(update_fields=["owner_roles"])
        source = allowed.get(connection.source)
        if (source is None or not sources.permitted(source, owner, connection.owner_roles)
                or connection.confirmed_at is None or connection.confirmed_at < oldest):
            withdraw(connection)
