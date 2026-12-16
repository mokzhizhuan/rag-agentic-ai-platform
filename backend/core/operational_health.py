"""Minimal public health responses and bounded, local dependency probes."""
import os
from django.http import JsonResponse
from django.views.decorators.http import require_safe
from .integration_views import database_probe


def redis_probe(host):
    from redis import Redis
    from redis.retry import Retry
    from redis.backoff import NoBackoff
    if host not in ('redis-cache', 'redis-broker'):
        return False
    try:
        with Redis(host=host, port=6379, socket_connect_timeout=.5, socket_timeout=.5,
                   retry=Retry(NoBackoff(), 0)) as client:
            return client.ping() is True
    except Exception:
        return False


def dependencies():
    checks = {'database': database_probe()['status'] == 'verified'}
    if os.getenv('RAG_AGENT_CACHE_BACKEND', 'sqlite') == 'redis' or os.getenv('RAG_PHASE13_DJANGO_CACHE','0') == '1':
        checks['cache'] = redis_probe('redis-cache')
    return checks


def result(payload, status=200):
    return JsonResponse(payload, status=status, headers={'Cache-Control':'no-store'})


@require_safe
def live(request):
    return result({'status':'ok'})


@require_safe
def ready(request):
    checks = dependencies()
    # DB is essential. Cache has a fallback; the broker is isolated from API.
    if not checks['database']:
        return result({'status':'unavailable'}, 503)
    return result({'status':'ok' if all(checks.values()) else 'degraded'})
