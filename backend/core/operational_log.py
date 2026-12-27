"""Allowlisted operational events, independent of arbitrary exception messages."""
import json
import logging
import re
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

_context = ContextVar('operational_id', default=None)
logger = logging.getLogger('rag.operations')
EVENTS = {'ai.answer', 'ai.run', 'ai.route', 'ai.model', 'http.completed', 'http.stream.closed', 'ai.failure', 'worker.tick', 'tool.completed'}
FAILURES = {'admission', 'connect_timeout', 'uncertain_timeout', 'connection', 'upstream_unavailable', 'upstream_rejected', 'other'}


def trace_id():
    """The ID of the request or job being worked on, to store with work that continues later."""
    return _context.get() or ''


def emit(event, **fields):
    if event not in EVENTS:
        return
    data = {'timestamp': datetime.now(timezone.utc).isoformat(), 'event': event,
            'correlation_id': _context.get()}
    for key in ('status', 'duration_ms', 'queue_ms', 'load_ms', 'read_ms', 'read_tokens', 'write_ms', 'tokens', 'cost_micros', 'count'):
        value = fields.get(key)
        if type(value) in (int, float) and 0 <= value < 10**10:
            data[key] = value
    for key, allowed in [('method', {'GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'}),
                         ('failure', FAILURES), ('provider', {'ollama'}),
                         ('tool', {'library_overview','create_draft'}),
                         ('worker', {'generation','agent','workflow','evaluation','source_sync'}),
                         ('reason', {'subject_missing','attribute_missing','broken_link','ambiguous','uncertain','not_current','unchecked','direct','clear','compared','second_look','none_close','refused','plan','retrieve','grade','read','compare','generate','verify'}),
                         ('result', {'answered','conflict','excerpt','abstained','no_evidence','evidence','withdrawn','cancelled','timeout','error','settled','released','uncertain'}),
                         ('outcome', {'success','busy','error','closed','exhausted'})]:
        value = fields.get(key)
        if isinstance(value, str) and value in allowed:
            data[key] = value
    model = fields.get('model')
    if isinstance(model, str) and re.fullmatch(r'[A-Za-z0-9_/:.-]{1,80}', model):
        data['model'] = model
    route = fields.get('route')
    if isinstance(route, str) and re.fullmatch(r'[A-Za-z0-9_/<>:.-]{1,160}', route):
        data['route'] = route
    try:
        logger.info(json.dumps(data, allow_nan=False, separators=(',', ':')))
    except Exception:
        pass  # A log that cannot be written must not fail the work it describes.


@contextmanager
def correlation(ident=None):
    token = _context.set(ident or uuid.uuid4().hex)
    try:
        yield
    finally:
        _context.reset(token)


class RequestTelemetry:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ident = uuid.uuid4().hex  # Never trust a client-supplied ID.
        start = time.monotonic()
        with correlation(ident):
            response = self.get_response(request)
            response['X-Request-ID'] = ident
            emit('http.completed', method=request.method, status=response.status_code,
                 route=getattr(getattr(request, 'resolver_match', None), 'route', None),
                 duration_ms=round((time.monotonic()-start)*1000, 3))
            if response.streaming and not response.is_async:
                original = iter(response.streaming_content)
                def stream():
                    outcome = 'closed'
                    try:
                        while True:
                            with correlation(ident):
                                try:
                                    item = next(original)
                                except StopIteration:
                                    outcome = 'exhausted'
                                    break
                            yield item
                    except Exception:
                        outcome = 'error'
                        raise
                    finally:
                        with correlation(ident):
                            emit('http.stream.closed', outcome=outcome,
                                 duration_ms=round((time.monotonic()-start)*1000,3))
                response.streaming_content = stream()
            return response
