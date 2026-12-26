"""People for tests, with the roles they need written out. Without a role nobody may do anything."""
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone

from . import rbac
from .authentication import TokenUser

# For the few tests of a rule that sits behind the role check and that no role could reach. The only shadow mode left.
shadow_only = override_settings(RAG_ACCESS_MODE="shadow")
USER, ENGINEER, ADMIN = "rag-user", "rag-ai-engineer", "rag-admin"


def signed_in(sub, *roles):
    """Someone signed in as an ordinary user, or with exactly the given roles."""
    return TokenUser({"sub": sub, "realm_access": {"roles": list(roles or (USER,))}})


def allowed(*subs, roles=(USER,)):
    """Record what these people may do, as their last request would have. Background work checks it."""
    from .models import AccessGrant
    for sub in subs:
        AccessGrant.objects.update_or_create(subject=sub, defaults=dict(roles=sorted(roles), confirmed_at=timezone.now(), revoked_at=None))


def _route_of(request, view, known=rbac.route_of):
    """Some tests call a view without its address. Look the address up, so its role rule still applies."""
    from django.urls import get_resolver
    if route := known(request, view):
        return route
    routes = [route for route, callback in rbac.walk(get_resolver().url_patterns) if getattr(callback, "cls", None) is type(view)]
    return next((r for r in routes if request.method in rbac.ROUTES.get(r, {}).get("methods", ())), routes[0] if routes else None)


def people(*subs, roles=(USER,), database=True):
    """Class decorator: these people have these roles from the start of every test. The role rules stay on."""
    def change(cls):
        before = cls.setUp

        def setUp(self):
            for p in [patch("core.rbac.route_of", _route_of)] + ([] if database else [patch("core.access.admit", lambda user: sorted(user.roles))]):
                p.start()
                self.addCleanup(p.stop)
            if database:
                allowed(*subs, roles=roles)
            before(self)
        cls.setUp = setUp
        return cls
    return change
