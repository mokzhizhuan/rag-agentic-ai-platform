"""Read-only local HTTP and dependency acceptance; no inference or external calls."""
import json
import os
import re
import requests


def main():
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    import django
    django.setup()
    from django.conf import settings
    from core.integration import probe
    from core.operational_health import dependencies
    checks = {}
    with requests.Session() as session:
        session.trust_env = False
        def get(path):
            return session.get('http://127.0.0.1:8000'+path, timeout=(2,10), allow_redirects=False)
        legacy = get('/api/health/')
        live = get('/api/health/live/')
        ready = get('/api/health/ready/')
        second = get('/api/health/live/')
        protected = get('/api/diagnostics/system-readiness/')
        checks['legacy_health'] = legacy.status_code == 200 and legacy.json().get('status') == 'ok'
        checks['liveness'] = live.status_code == 200 and live.json() == {'status':'ok'}
        checks['readiness'] = ready.status_code == 200 and ready.json() == {'status':'ok'}
        checks['no_store'] = all(r.headers.get('Cache-Control') == 'no-store' for r in (live,ready))
        ids = [r.headers.get('X-Request-ID','') for r in (live,ready,second)]
        checks['correlation_ids'] = len(set(ids)) == 3 and all(re.fullmatch(r'[a-f0-9]{32}', x) for x in ids)
        checks['diagnostics_protected'] = protected.status_code in (401,403)
        deps = dependencies()
        checks['database'] = deps['database']
        if 'cache' in deps:
            checks['configured_cache'] = deps['cache']
        probes = [probe('keycloak', settings.KEYCLOAK_JWKS_URL,session.get),
                  probe('ollama',os.getenv('OLLAMA_BASE_URL','http://host.docker.internal:11434'),session.get),
                  probe('langflow',os.getenv('LANGFLOW_BASE_URL','http://langflow:7860'),session.get)]
        checks['keycloak_reachable'] = probes[0]['status'] == 'reachable'
        checks['ollama_reachable'] = probes[1]['status'] == 'reachable'
        # Langflow is optional and its status is observational.
    report = {'status':'pass' if all(checks.values()) else 'fail','checks':checks,
              'dependencies':deps,'local_probes':probes,'request_ids':ids,
              'scope':'local HTTP and read-only dependency checks; no real JWT login, inference or workflow execution', 'paid_calls':False}
    print(json.dumps(report,sort_keys=True))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
