"""Local Celery delivery observation; not a distributed worker heartbeat."""
import json
import os
import time
from pathlib import Path
from .operational_log import correlation, emit

MARKER = Path('/tmp/rag-phase13-worker-activity.json')


def record(state):
    # Best effort; telemetry must not change task delivery or job state.
    temp = MARKER.with_name(MARKER.name + '.' + str(os.getpid()))
    try:
        temp.write_text(json.dumps({'state':state, 'timestamp':time.time()}), encoding='utf-8')
        temp.replace(MARKER)
    except OSError:
        pass


def observation(now=None):
    try:
        data = json.loads(MARKER.read_text(encoding='utf-8'))
        age = (time.time() if now is None else now) - data['timestamp']
        state = data['state']
        if state not in ('running','idle') or not 0 <= age <= (930 if state == 'running' else 30):
            return {'status':'stale'}
        return {'status':'observed','state':state,'age_seconds':round(age,2)}
    except (OSError, ValueError, TypeError, KeyError):
        return {'status':'not_observed'}


def observed_tick(worker, work):
    with correlation():
        start = time.monotonic()
        record('running')
        try:
            value = work()
            if value:
                emit('worker.tick', worker=worker, outcome='success', duration_ms=round((time.monotonic()-start)*1000,3))
            return value
        except Exception:
            emit('worker.tick', worker=worker, outcome='error', duration_ms=round((time.monotonic()-start)*1000,3))
            raise
        finally:
            record('idle')
