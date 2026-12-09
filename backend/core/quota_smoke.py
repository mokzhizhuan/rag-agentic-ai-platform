"""Synthetic internal API benchmark; no AI, documents, jobs or paid calls."""
import json
import os
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')


def main():
    import django
    django.setup()
    from django.db import connection, close_old_connections
    from rest_framework.test import APIRequestFactory, force_authenticate
    from core.authentication import TokenUser
    from core.models import QuotaCounter
    from core.quotas import owner_key, enabled
    from core.views import me

    if connection.settings_dict['NAME'] != 'ragdb' or not enabled():
        raise RuntimeError('Expected local ragdb with quotas enabled.')
    marker = 'phase13-quota-smoke-' + uuid4().hex
    owners = [marker + suffix for suffix in ('-a', '-b', '-timing')]
    keys = [owner_key(owner) for owner in owners]
    report = {'benchmark': 'phase13-quotas', 'status': 'fail', 'checks': {},
              'scope': 'direct internal authenticated API view; no Keycloak login or AI execution',
              'samples_each': 20, 'automatic_ai_calls': False, 'cleanup': 'synthetic counter keys only'}

    def request(owner):
        req = APIRequestFactory().get('/api/auth/me/')
        force_authenticate(req, user=TokenUser({'sub': owner}))
        return me(req)

    def sample(flag):
        with patch.dict(os.environ, {'RAG_PHASE13_QUOTAS': flag, 'RAG_QUOTA_GENERAL_PER_MINUTE': '300'}):
            assert request(owners[2]).status_code == 200  # warm-up
            times = []
            for _ in range(report['samples_each']):
                started = perf_counter()
                result = request(owners[2])
                times.append((perf_counter()-started)*1000)
                if result.status_code != 200:
                    raise RuntimeError('Unexpected synthetic benchmark rejection.')
            return median(times)

    try:
        with patch.dict(os.environ, {'RAG_QUOTA_GENERAL_PER_MINUTE': '2'}):
            first, second, third = (request(owners[0]) for _ in range(3))
            checks = report['checks']
            checks['first_two_allowed'] = first.status_code == second.status_code == 200
            checks['third_rejected'] = third.status_code == 429
            checks['retry_after'] = third.get('Retry-After') == '60'
            checks['other_owner_allowed'] = request(owners[1]).status_code == 200
            checks['durable_counter'] = QuotaCounter.objects.get(owner_key=keys[0], scope='general').hits == 2
            checks['no_raw_owner_key'] = not QuotaCounter.objects.filter(owner_key__in=owners).exists()
        report['disabled_median_ms'] = sample('0')
        report['enabled_median_ms'] = sample('1')
        report['overhead_median_difference_ms'] = report['enabled_median_ms'] - report['disabled_median_ms']
        report['status'] = 'pass' if all(report['checks'].values()) else 'fail'
    except Exception as exc:
        report['error_type'] = type(exc).__name__
    finally:
        try:
            QuotaCounter.objects.filter(owner_key__in=keys, scope='general').delete()
            report['checks']['synthetic_cleanup'] = not QuotaCounter.objects.filter(owner_key__in=keys).exists()
            if not report['checks']['synthetic_cleanup']:
                report['status'] = 'fail'
        except Exception as exc:
            report['status'] = 'fail'
            report['cleanup_error_type'] = type(exc).__name__
        close_old_connections()
        print(json.dumps(report, sort_keys=True))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
