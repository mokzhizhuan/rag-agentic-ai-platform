"""Enforces the role policy on every API route. Unknown routes, methods and roles are refused."""
from django.urls import URLResolver
from rest_framework.permissions import BasePermission

from . import access, quotas
from .rbac_policy import ROLES, ROUTES, capabilities, decision
from .request_roles import current_roles

PLAIN = ('api/health/live/', 'api/health/ready/')  # Public, and not Django REST framework views.


def profile(user):
    roles = getattr(user, 'roles', [])
    return {'mode': 'enforced' if access.enforcing() else 'shadow',
            'roles': sorted(set(roles).intersection(ROLES)) if isinstance(roles, list) else [],
            'permissions': sorted(capabilities(roles)),
            'live_enforcement': access.enforcing()}


def route_of(request, view):
    """The registered route. A view called without one is refused."""
    return getattr(getattr(request, 'resolver_match', None), 'route', None)


class RolePermission(BasePermission):
    message = 'Your account does not have the role for this action.'

    def has_permission(self, request, view):
        user = request.user
        if quotas.is_trusted_generation():  # The file worker runs a stored job through this view, without a sign-in.
            return not access.problem(user.sub, 'artifact.write')
        signed_in = bool(getattr(user, 'is_authenticated', False))
        # Errors here are not caught: a failed check must never let the request through.
        if signed_in and access.enforcing():
            roles = access.admit(user)
            if roles is None:
                self.message = 'Your access was ended. Sign in again.'
                return False
            user.roles = roles
            current_roles.set((user.sub, tuple(roles)))
        allowed, reason = decision(route_of(request, view), request.method, signed_in and not getattr(user, 'is_service', False),
                                   getattr(user, 'roles', ()))
        # No role, identity, prompt, or raw path is logged or persisted.
        request.access_decision = (allowed, reason)
        return allowed or not access.enforcing()


def walk(patterns, prefix=''):
    for item in patterns:
        route = prefix + str(item.pattern)
        if isinstance(item, URLResolver):
            yield from walk(item.url_patterns, route)
        else:
            yield route, item.callback


def install_permissions(patterns):
    for route, callback in walk(patterns):
        if not route.startswith('api/'):
            continue
        cls = getattr(callback, 'cls', None)
        if cls is None:
            if route not in PLAIN:
                raise RuntimeError(f'Unprotected API route: {route}')
            continue
        # DRF instance kwargs override class properties. Do not silently bypass.
        if 'permission_classes' in getattr(callback, 'initkwargs', {}):
            raise RuntimeError(f'Permission override on API route: {route}')
        missing = methods(cls) - set(ROUTES.get(route, {}).get('methods', {}))
        if missing:
            raise RuntimeError(f'No role rule for {route}: {", ".join(sorted(missing))}')
        if RolePermission not in cls.permission_classes:
            cls.permission_classes = (*cls.permission_classes, RolePermission)


def methods(cls):
    return {m.upper() for m in cls.http_method_names if m not in ('head', 'options') and hasattr(cls, m)}
