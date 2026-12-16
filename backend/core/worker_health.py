import json
import os
from .worker_activity import observation


def main():
    mode = os.getenv('RAG_TASK_EXECUTION_MODE', 'polling')
    if mode != 'celery':
        print(json.dumps({'status':'not_checked','scope':'Celery only'}))
        return 1
    # Redis ping is performed from the worker network, not the API network.
    os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
    import django
    django.setup()
    from .operational_health import redis_probe
    broker = redis_probe('redis-broker')
    activity = observation()
    result = {'status':'pass' if broker and activity['status']=='observed' else 'fail',
              'broker_reachable':broker,'activity':activity,'scope':'recent delivery observation; not job success or a heartbeat during inference'}
    print(json.dumps(result,sort_keys=True))
    return 0 if result['status']=='pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
