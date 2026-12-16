"""Shadow-only deployment; strict candidate is for isolated Django tests only."""
from django.conf import settings
from django.urls import URLResolver
from rest_framework.permissions import BasePermission
from .rbac_policy import capabilities, decision, ROUTES, ROLES


def strict_test():
    return getattr(settings, 'R6_ISOLATED_PERMISSION_TEST', False) is True


def profile(user):
    roles = getattr(user, 'roles', [])
    return {'mode': 'isolated-test' if strict_test() else 'shadow',
            'roles': sorted(set(roles).intersection(ROLES)) if isinstance(roles, list) else [],
            'permissions': sorted(capabilities(roles)),
            'live_enforcement': False}


class CandidatePermission(BasePermission):
    message = 'Operation is not authorized by the candidate policy.'

    def has_permission(self, request, view):
        match = getattr(request, 'resolver_match', None)
        route = getattr(match, 'route', None)
        user = request.user
        allowed, reason = decision(route, request.method,
                                   bool(getattr(user, 'is_authenticated', False)),
                                   getattr(user, 'roles', ()))
        # No role, identity, prompt, or raw path is logged or persisted.
        request.r6_candidate_decision = (allowed, reason)
        if not strict_test():
            return True
        return allowed


def walk(patterns, prefix=''):
    for item in patterns:
        route = prefix + str(item.pattern)
        if isinstance(item, URLResolver):
            yield from walk(item.url_patterns, route)
        else:
            yield route, item.callback


def install_candidate_permissions(patterns):
    for route, callback in walk(patterns):
        if not route.startswith('api/'):
            continue
        cls = getattr(callback, 'cls', None)
        if cls is None:
            if strict_test() and route not in ('api/health/live/', 'api/health/ready/'):
                raise RuntimeError('Unreviewed non-DRF API route.')
            continue
        kwargs = getattr(callback, 'initkwargs', {})
        # DRF instance kwargs override class properties. Do not silently bypass.
        if 'permission_classes' in kwargs:
            raise RuntimeError('Unsupported permission class override.')
        existing = tuple(cls.permission_classes)
        if CandidatePermission not in existing:
            cls.permission_classes = (*existing, CandidatePermission)


def runtime_inventory(patterns):
    rows = []
    for route, callback in walk(patterns):
        if not route.startswith('api/'):
            continue
        cls = getattr(callback, 'cls', None)
        methods = sorted(m.upper() for m in getattr(cls, 'http_method_names', ())
                         if m not in ('head', 'options') and hasattr(cls, m)) if cls else ['GET']
        registered = ROUTES.get(route, {})
        rows.append({'route': route, 'methods': methods,
                     'candidate_installed': cls is not None and CandidatePermission in cls.permission_classes,
                     'unclassified': sorted(set(methods) - set(registered.get('methods', {}))),
                     'review_required': registered.get('review_required', ['Unknown route.'])})
    return rows
