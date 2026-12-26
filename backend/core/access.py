"""Who may do what, decided on the server for every request and every background step.

A role never opens another person's content: ownership is checked separately, for administrators too.
Workers have no sign-in, so each request stores the roles it proved; work done later uses that record
only while it is recent and not revoked.
"""
import os
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from .rbac_policy import capabilities
from .request_roles import current_roles

REFRESH = timedelta(minutes=5)      # How often an unchanged record is confirmed again.


def read_mode(environ, *, public):
    """"enforce", or "shadow" (only log decisions) in explicitly isolated development. Anything else stops the start."""
    mode = environ.get("RAG_ACCESS_MODE", "") or "enforce"
    if mode not in ("enforce", "shadow"):
        raise ImproperlyConfigured("RAG_ACCESS_MODE must be enforce or shadow")
    if mode == "shadow" and (environ.get("RAG_ISOLATED_DEVELOPMENT") != "1" or public):
        raise ImproperlyConfigured("RAG_ACCESS_MODE=shadow needs RAG_ISOLATED_DEVELOPMENT=1 and a server that only answers on localhost")
    return mode


def enforcing():
    return getattr(settings, "RAG_ACCESS_MODE", "enforce") != "shadow"


def max_age():
    hours = int(os.getenv("RAG_ACCESS_MAX_AGE_HOURS", "72"))
    if not 1 <= hours <= 24 * 90:
        raise ImproperlyConfigured("RAG_ACCESS_MAX_AGE_HOURS must be between 1 and 2160")
    return timedelta(hours=hours)


def admit(user):
    """The roles this sign-in may use now, or None when access was revoked. Records them for background work."""
    from .models import AccessGrant
    roles, issued, now = sorted(set(getattr(user, "roles", ()))), getattr(user, "issued_at", 0), timezone.now()

    def settled(grant):
        """(True, answer) when nothing has to be stored."""
        if grant.revoked_at and issued <= grant.revoked_at.timestamp():
            return True, None
        if issued < grant.token_issued_at:
            return True, [r for r in roles if r in grant.roles]  # An older sign-in never regains a role that was taken away since.
        return grant.roles == roles and not grant.revoked_at and grant.token_issued_at == issued and grant.confirmed_at >= now - REFRESH, roles
    grant = AccessGrant.objects.filter(pk=user.sub).first()
    if grant and (done := settled(grant))[0]:
        return done[1]
    with transaction.atomic():
        AccessGrant.objects.bulk_create([AccessGrant(subject=user.sub, confirmed_at=now)], ignore_conflicts=True)
        grant = AccessGrant.objects.select_for_update().get(pk=user.sub)
        done, answer = settled(grant)  # Access may have been revoked since the first look; that must not be undone.
        if not done:
            grant.roles, grant.token_issued_at, grant.confirmed_at, grant.revoked_at = roles, issued, now, None
            grant.save()
    return answer


def problem(owner, *needed):
    """Why background work for this person must not start or finish: "" or "access_revoked"."""
    if not enforcing():
        return ""
    from .models import AccessGrant
    grant = AccessGrant.objects.filter(pk=owner).first()
    ok = grant and not grant.revoked_at and grant.confirmed_at >= timezone.now() - max_age() and set(needed) <= capabilities(grant.roles)
    return "" if ok else "access_revoked"


def still_allowed(user, *needed):
    """Asked again right before a long answer is saved or finished."""
    if not enforcing():
        return True
    roles = admit(user)
    return roles is not None and set(needed) <= capabilities(roles)


def may_read_documents(owner):
    """Inside a request: whether the person asking may read documents at all. Workers check with problem()."""
    asking = current_roles.get()
    return not enforcing() or asking is None or asking[0] != owner or "knowledge.read" in capabilities(asking[1])


def revoke(subject):
    """End access at once. Signing in again restores what the identity server still grants."""
    from .models import AccessGrant
    now = timezone.now()
    AccessGrant.objects.update_or_create(subject=subject, defaults=dict(roles=[], revoked_at=now, confirmed_at=now))
