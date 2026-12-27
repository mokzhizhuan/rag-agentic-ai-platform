"""Opt-in admission for application-owned local inference; no paid fallback.

Dedicated PostgreSQL sessions coordinate covered calls across processes. The
circuit breaker is process-local (not a distributed availability guarantee).
"""
import os
import threading
import time
from collections import deque
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass

import requests


class ResourceError(requests.RequestException):
    """Safe failure; compatible with existing provider exception handling."""


def enabled():
    flag = os.getenv('RAG_AI_RESOURCES', '0')
    if flag not in ('0', '1'):
        raise ValueError('Invalid RAG_AI_RESOURCES.')
    return flag == '1'


def integer(name, default, low, high):
    value = int(os.getenv(name, str(default)))
    if not low <= value <= high:
        raise ValueError('Invalid AI resource configuration: ' + name)
    return value


def settings():
    # RAG_AI_QUEUE_SECONDS: a longer queue for small servers, where four written answers in a row take more than 30 seconds.
    return dict(wait=integer('RAG_AI_QUEUE_SECONDS', 0, 0, 120) or integer('RAG_AI_WAIT_SECONDS', 5, 0, 30),
                connect=integer('RAG_AI_CONNECT_SECONDS', 10, 1, 30),
                read=integer('RAG_AI_READ_SECONDS', 180, 10, 600),
                retries=integer('RAG_AI_CONNECT_RETRIES', 1, 0, 2),
                threshold=integer('RAG_AI_BREAKER_FAILURES', 3, 1, 10),
                cooldown=integer('RAG_AI_BREAKER_SECONDS', 30, 1, 300),
                keep=integer('RAG_AI_KEEP_ALIVE_SECONDS', 60, 0, 900))


def keep_alive(default):
    return str(settings()['keep']) + 's' if enabled() else default


def read_timeout(default):
    return settings()['read'] if enabled() else default


def failure_kind(exc):
    if isinstance(exc, ResourceError):
        return 'admission'
    if isinstance(exc, requests.ConnectTimeout):
        return 'connect_timeout'
    if isinstance(exc, requests.Timeout):
        return 'uncertain_timeout'
    if isinstance(exc, requests.ConnectionError):
        return 'connection'
    status = getattr(getattr(exc, 'response', None), 'status_code', None)
    if status is None:
        status = getattr(exc, 'status_code', None)
    if isinstance(status, int):
        if status == 429 or status >= 500:
            return 'upstream_unavailable'
        return 'upstream_rejected'
    # httpx/SDK errors are classified by type, without inspecting private text.
    if type(exc).__name__ in ('ConnectError', 'ConnectTimeout', 'ReadTimeout', 'ReadError', 'RemoteProtocolError', 'PoolTimeout'):
        return 'connection'
    return 'other'


@dataclass
class Breaker:
    failures: int = 0
    until: float = 0.0
    probing: bool = False


_state = Breaker()
_waiting = ContextVar('ai_queue_ms', default=None)  # A list, so the steps of a run, which get copies of the context, add to the same number.
_mutex = threading.Lock()
_held = ContextVar('ai_turn_held', default=False)  # This request already has the turn; its calls do not queue again.


def count_waiting():
    """From here on, collect how long this request waits for the local model: [milliseconds]."""
    total = [0.0]
    _waiting.set(total)
    return total


def _waited(since):
    if (total := _waiting.get()) is not None:
        total[0] += (time.monotonic() - since) * 1000


def _enter(cfg):
    with _mutex:
        if _state.until:
            if time.monotonic() < _state.until or _state.probing:
                raise ResourceError('Local AI provider temporarily unavailable.')
            _state.probing = True
            return True
        return False


def _finish(cfg, probe, outcome):
    with _mutex:
        if outcome == 'success':
            _state.failures = 0
            _state.until = 0.0
        elif outcome in ('connect_timeout', 'uncertain_timeout', 'connection', 'upstream_unavailable'):
            _state.failures += 1
            if probe or _state.failures >= cfg['threshold']:
                _state.until = time.monotonic() + cfg['cooldown']
        # A cancellation or non-availability error does not prove recovery.
        if probe:
            _state.probing = False


@contextmanager
def inference_slot(cfg):
    import psycopg
    from django.db import connections
    db = connections['default'].settings_dict
    try:
        conn = psycopg.connect(dbname=db['NAME'], user=db['USER'], password=db['PASSWORD'],
                               host=db['HOST'] or 'localhost', port=db['PORT'] or 5432,
                               connect_timeout=5, autocommit=True,
                               application_name='rag-ai-admission', options='-c default_transaction_read_only=on -c statement_timeout=2000')
    except psycopg.Error:
        raise ResourceError('Local AI admission unavailable.') from None
    with conn:
        try:
            if not conn.execute('SELECT pg_try_advisory_lock(%s,%s)', (1101003, 90)).fetchone()[0]:
                if not cfg['wait']:
                    raise ResourceError('Local AI capacity is busy; try again later.')
                # PostgreSQL serves waiting sessions in the order they came, so nobody is overtaken.
                conn.execute(f"SET statement_timeout = 0; SET lock_timeout = '{int(cfg['wait'])}s'")
                conn.execute('SELECT pg_advisory_lock(%s,%s)', (1101003, 90))
        except psycopg.errors.LockNotAvailable:
            raise ResourceError('Local AI capacity is busy; try again later.') from None
        except psycopg.Error:
            raise ResourceError('Local AI admission unavailable.') from None
        yield  # physical connection close releases lock, including exceptions


@contextmanager
def local_call(provider='ollama'):
    if provider != 'ollama' or not enabled():
        yield
        return
    cfg = settings()
    # Acquire the cross-process lock before updating the process-local breaker.
    asked = time.monotonic()
    with nullcontext() if _held.get() else inference_slot(cfg):
        _waited(asked)
        probe = _enter(cfg)
        outcome = 'other'
        try:
            yield
            outcome = 'success'
        except Exception as exc:
            outcome = failure_kind(exc)
            from core.operational_log import emit
            emit('ai.failure', provider='ollama', failure=outcome)
            raise
        finally:
            _finish(cfg, probe, outcome)


class Turns:
    """One at a time, in the order they came."""
    def __init__(self):
        self.lock, self.waiting, self.busy = threading.Lock(), deque(), False

    @contextmanager
    def __call__(self):
        with self.lock:
            turn = None
            if self.busy:
                turn = threading.Event()
                self.waiting.append(turn)
            self.busy = True
        try:
            if turn:
                turn.wait()
        except BaseException:  # Interrupted while waiting: leave the queue, or pass on a turn that just came.
            with self.lock:
                if turn in self.waiting:
                    self.waiting.remove(turn)
                    raise
            self._next()
            raise
        try:
            yield
        finally:
            self._next()

    def _next(self):
        with self.lock:
            if self.waiting:
                self.waiting.popleft().set()
            else:
                self.busy = False


_short = Turns()


@contextmanager
def short_call(provider='ollama'):
    """For calls of a second or less: embeddings and yes/no questions.

    Two of them at once compete for the same processor cores and each takes many times as long.
    Written answers do not take a turn here, so nobody waits for a long one. With admission
    control on, its queue already does this across processes.
    """
    if provider != 'ollama' or enabled() or os.getenv('RAG_SHORT_CALL_TURNS', '1') != '1':
        with local_call(provider):
            yield
        return
    asked = time.monotonic()
    with nullcontext() if _held.get() else _short():
        _waited(asked)
        yield


def has_turn():
    """Whoever holds the turn must not wait for a request that is still waiting for it."""
    return _held.get()


@contextmanager
def one_turn():
    """One turn for several short calls of one question, so it does not wait behind a written answer for each of them.

    First come, first served, across processes with admission control on. The turn ends with the block, also on an
    error or a cancellation, and with the database connection when the process dies.
    """
    if _held.get():
        yield
        return
    asked = time.monotonic()
    with inference_slot(settings()) if enabled() else _short():
        _waited(asked)
        token = _held.set(True)
        try:
            yield
        finally:
            _held.reset(token)


def local_post(post, url, **kwargs):
    """Call inside local_call; retry only explicit pre-send ConnectTimeout.

    Requests documents ConnectTimeout as safe to retry. No response/read
    timeout, HTTP status, or streaming failure is retried here.
    """
    if not enabled():
        return post(url, **kwargs)
    cfg = settings()
    kwargs['timeout'] = (cfg['connect'], cfg['read'])
    kwargs['allow_redirects'] = False
    if isinstance(kwargs.get('json'), dict):
        kwargs['json'] = dict(kwargs['json'], keep_alive=keep_alive('5m'))
    for attempt in range(cfg['retries'] + 1):
        try:
            return post(url, **kwargs)
        except requests.ConnectTimeout:
            if attempt == cfg['retries']:
                raise
            time.sleep(.2 * (2 ** attempt))


def guarded_stream(factory, provider='ollama'):
    """Keep the slot until exhaustion, error, or explicit generator close."""
    if provider != 'ollama' or not enabled():
        yield from factory()
        return
    with local_call(provider):
        stream = iter(factory())
        try:
            yield from stream
        finally:
            close = getattr(stream, 'close', None)
            if close:
                close()
