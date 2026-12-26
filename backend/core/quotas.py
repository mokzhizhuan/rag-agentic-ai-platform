"""Opt-in local admission controls, backed by PostgreSQL rather than evictable caches.

Fixed windows count admitted attempts, not successful calls or provider tokens.
Keep transaction locks short; session slots are held on dedicated connections.
"""
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import hashlib
import os
import re

from django.conf import settings
from django.db import DatabaseError, connection, connections, transaction
from django.db.models import Sum
from rest_framework.exceptions import APIException, PermissionDenied, Throttled
from rest_framework.throttling import BaseThrottle

from config.text_providers import EXTERNAL_TEXT_PROVIDERS


class QuotaUnavailable(APIException):
    status_code = 503
    default_detail = 'Request admission is temporarily unavailable. Try again later.'
    default_code = 'quota_unavailable'


class StorageQuotaExceeded(APIException):
    status_code = 429
    default_detail = 'Document storage limit reached. Remove unused documents before uploading.'
    default_code = 'storage_quota'


# scope -> (environment suffix, default count, window seconds)
RATES = {
    'general': ('GENERAL_PER_MINUTE', 300, 60),
    'chat': ('CHAT_PER_MINUTE', 20, 60),
    'stream': ('STREAM_PER_MINUTE', 10, 60),
    'generation': ('GENERATION_PER_MINUTE', 5, 60),
    'agent': ('AGENT_PER_MINUTE', 5, 60),
    'ingestion': ('INGESTION_PER_MINUTE', 10, 60),
    'benchmark': ('BENCHMARK_PER_MINUTE', 3, 60),
    'retrieval': ('RETRIEVAL_PER_MINUTE', 20, 60),
    'paid': ('PAID_PER_DAY', 10, 86400),
    'paid_global': ('PAID_GLOBAL_PER_DAY', 50, 86400),
    'paid_minute': ('PAID_PER_MINUTE', 10, 60),
    'paid_global_minute': ('PAID_GLOBAL_PER_MINUTE', 50, 60),
}
CAPS = {
    'GENERATION_ACTIVE': 3,
    'GENERATION_GLOBAL_ACTIVE': 10,
    'INGESTION_ACTIVE': 2,
    'INGESTION_GLOBAL_ACTIVE': 4,
    'DOCUMENT_COUNT': 100,
    'DOCUMENT_MIB': 500,
    'CHAT_ACTIVE': 2,
    'CHAT_GLOBAL_ACTIVE': 4,
    'SYNC_GENERATION_ACTIVE': 1,
    'SYNC_GENERATION_GLOBAL_ACTIVE': 1,
    'BENCHMARK_ACTIVE': 1,
    'BENCHMARK_GLOBAL_ACTIVE': 1,
}
_INTERNAL_GENERATION = ContextVar('phase13_internal_generation', default=False)


def enabled():
    value = os.getenv('RAG_PHASE13_QUOTAS', '0')
    if value not in ('0', '1'):
        raise QuotaUnavailable()
    return value == '1'


def limit(name, default, maximum=100000):
    value = os.getenv('RAG_QUOTA_' + name, str(default))
    if not (value.isascii() and value.isdecimal() and len(value) <= 6 and 1 <= int(value) <= maximum):
        raise QuotaUnavailable()
    return int(value)


def cap(name):
    # Bound the number of session locks we may try per request.
    maximum = 32 if name in ('CHAT_ACTIVE', 'CHAT_GLOBAL_ACTIVE', 'SYNC_GENERATION_ACTIVE',
                             'SYNC_GENERATION_GLOBAL_ACTIVE', 'BENCHMARK_ACTIVE', 'BENCHMARK_GLOBAL_ACTIVE',
                             'INGESTION_ACTIVE', 'INGESTION_GLOBAL_ACTIVE') else 100000
    return limit(name, CAPS[name], maximum)


def paid_quota_scopes():
    window = os.getenv('RAG_HOSTED_QUOTA_WINDOW_SECONDS', '86400')
    if window == '60':
        return 'paid_minute', 'paid_global_minute'
    if window == '86400':
        return 'paid', 'paid_global'
    raise QuotaUnavailable()


def validate_configuration():
    enabled()
    paid_quota_scopes()
    for name, default, _ in RATES.values():
        limit(name, default)
    for name in CAPS:
        cap(name)


@contextmanager
def trusted_generation_execution():
    """Only the existing DB-claimed worker uses this; no HTTP-controlled flag."""
    token = _INTERNAL_GENERATION.set(True)
    try:
        yield
    finally:
        _INTERNAL_GENERATION.reset(token)


def is_trusted_generation():
    return _INTERNAL_GENERATION.get()


def identity(request):
    sub = getattr(request.user, 'sub', None)
    if not isinstance(sub, str) or not 1 <= len(sub) <= 120 or sub != sub.strip() or any(ord(c) < 32 or ord(c) == 127 for c in sub):
        raise PermissionDenied('Invalid authenticated identity.')
    return sub


def owner_key(sub):
    return hashlib.sha256((settings.KEYCLOAK_ISSUER + '\0' + sub).encode('utf-8')).hexdigest()


# Global counters use a reserved value outside the hexadecimal owner-key space.
GLOBAL_KEY = 'global'


def consume(key, scope):
    name, default, seconds = RATES[scope]
    maximum = limit(name, default)
    # One row per owner/scope; DB time defines the window. An older concurrent
    # statement cannot overwrite a newer window. Row-lock serialization prevents
    # lost updates. Rejected attempts do not increment this scope.
    sql = """
        INSERT INTO core_quota_counter (owner_key, scope, window_start, hits, updated_at)
        VALUES (%s, %s, floor(extract(epoch FROM clock_timestamp()) / %s)::bigint * %s, 1, clock_timestamp())
        ON CONFLICT (owner_key, scope) DO UPDATE SET
          hits = CASE WHEN core_quota_counter.window_start < EXCLUDED.window_start
                      THEN 1 ELSE core_quota_counter.hits + 1 END,
          window_start = EXCLUDED.window_start,
          updated_at = GREATEST(core_quota_counter.updated_at, EXCLUDED.updated_at)
        WHERE core_quota_counter.window_start < EXCLUDED.window_start
           OR (core_quota_counter.window_start = EXCLUDED.window_start AND core_quota_counter.hits < %s)
        RETURNING hits
    """
    try:
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("SET LOCAL lock_timeout = '2000ms'")
                cur.execute("SET LOCAL statement_timeout = '3000ms'")
                cur.execute(sql, [key, scope, seconds, seconds, maximum])
                row = cur.fetchone()
    except DatabaseError:
        raise QuotaUnavailable() from None
    if row is None:
        # Conservative retry guidance (at most one whole window under normal clock).
        raise Throttled(wait=seconds, detail='Request limit reached.')
    return row[0]


POST_SCOPES = {
    '/api/chat/ask/': ('chat',),
    '/api/chat/ask-stream/': ('chat', 'stream'),
    '/api/artifacts/': ('generation',),
    '/api/artifacts/jobs/': ('generation',),
    '/api/chat/agent-runs/': ('agent',),
    '/api/workflows/runs/': ('agent',),
    '/api/evaluation/quality/jobs/': ('benchmark',),
    '/api/knowledge/documents/': ('ingestion',),
    '/api/knowledge/search/': ('retrieval',),
    '/api/knowledge/retrieval-comparison/': ('benchmark',),
    '/api/knowledge/research-lab/': ('retrieval',),
    '/api/knowledge/ai-search/': ('retrieval',),
    '/api/benchmarks/compare/': ('benchmark',),
    '/api/langflow/run/': ('chat',),
    '/api/langflow/rag/': ('chat',),
}


def control_request(method, path):
    # Recovery/control-plane requests must remain usable at a quota boundary.
    if method == 'DELETE' and re.fullmatch(r'/api/artifacts/jobs/\d+/', path):
        return True
    return method == 'POST' and bool(re.fullmatch(
        r'/api/(?:chat/agent-runs|workflows/runs|evaluation/quality/jobs)/[0-9a-fA-F-]{36}/(?:cancel/|approvals/[0-9a-fA-F-]{36}/)', path))


def paid_admission(request, path):
    # This is a coarse admission count, not a monetary/token budget. Unknown
    # external workflow internals are deliberately not represented as measured usage.
    embed_paid = os.getenv('EMBEDDING_PROVIDER', 'ollama').strip().lower() == 'openai'
    if path == '/api/chat/ask/':
        return embed_paid or os.getenv('AI_PROVIDER', 'ollama').strip().lower() in EXTERNAL_TEXT_PROVIDERS
    if path in ('/api/chat/ask-stream/', '/api/artifacts/', '/api/artifacts/jobs/'):
        data = request.data
        provider = data.get('provider', 'ollama') if isinstance(data, Mapping) else 'ollama'
        if path == '/api/chat/ask-stream/':
            return provider in EXTERNAL_TEXT_PROVIDERS or embed_paid
        return provider != 'openrouter' and provider in EXTERNAL_TEXT_PROVIDERS
    if path in ('/api/knowledge/documents/', '/api/knowledge/search/', '/api/knowledge/retrieval-comparison/',
                '/api/benchmarks/compare/', '/api/langflow/rag/', '/api/chat/agent-runs/'):
        return embed_paid
    return False


class OwnerQuotaThrottle(BaseThrottle):
    """DRF invokes throttles after authentication and permission checks."""
    def allow_request(self, request, view):
        if not getattr(request.user, 'is_authenticated', False):
            return True
        path = request.path_info
        if _INTERNAL_GENERATION.get() and request.method == 'POST' and path == '/api/artifacts/':
            return True
        if path == '/api/health/' or control_request(request.method, path) or not enabled():
            return True
        key = owner_key(identity(request))
        consume(key, 'general')
        if request.method == 'POST':
            scopes = POST_SCOPES.get(path, ())
            for scope in scopes:
                consume(key, scope)
            if scopes and paid_admission(request, path):
                owner_scope, global_scope = paid_quota_scopes()
                consume(key, owner_scope)
                consume(GLOBAL_KEY, global_scope)
        return True


def _admission_lock(number):
    if not connection.in_atomic_block:
        raise RuntimeError('Workload admission requires a transaction.')
    try:
        with connection.cursor() as cur:
            cur.execute("SET LOCAL lock_timeout = '2000ms'")
            cur.execute("SET LOCAL statement_timeout = '5000ms'")
            cur.execute('SELECT pg_advisory_xact_lock(%s,%s)', [1307000, number])
    except DatabaseError:
        raise QuotaUnavailable() from None


def check_generation(owner):
    """Caller holds the admission transaction through creation of the job."""
    if not enabled():
        return
    from artifacts.jobs import GenerationJob
    _admission_lock(1)
    try:
        active = GenerationJob.objects.filter(status__in=('queued', 'running'))
        if active.filter(owner_sub=owner).count() >= cap('GENERATION_ACTIVE') or active.count() >= cap('GENERATION_GLOBAL_ACTIVE'):
            raise Throttled(wait=10, detail='Generation queue limit reached.')
    except DatabaseError:
        raise QuotaUnavailable() from None


def check_ingestion(owner, incoming_bytes):
    """Serialize admission through document row creation, not through indexing."""
    if not enabled():
        return
    from knowledge.models import KnowledgeDocument
    _admission_lock(2)
    try:
        docs = KnowledgeDocument.objects.filter(owner_sub=owner)
        active = KnowledgeDocument.objects.filter(status='processing')
        if active.filter(owner_sub=owner).count() >= cap('INGESTION_ACTIVE') or active.count() >= cap('INGESTION_GLOBAL_ACTIVE'):
            raise Throttled(wait=10, detail='Document ingestion limit reached.')
        total = docs.aggregate(total=Sum('byte_size'))['total'] or 0
        if docs.count() >= cap('DOCUMENT_COUNT') or total + incoming_bytes > cap('DOCUMENT_MIB') * 1024 * 1024:
            raise StorageQuotaExceeded()
    except DatabaseError:
        raise QuotaUnavailable() from None


def _slot_id(scope, owner, index):
    raw = hashlib.sha256(f'{scope}\0{owner}\0{index}'.encode()).digest()
    return int.from_bytes(raw[:4], 'big', signed=True)


def acquire_slots(scope, owner, owner_cap, global_cap):
    """Dedicated DB session. Session loss releases locks (documented limitation)."""
    import psycopg
    db = connections['default'].settings_dict
    conn = None
    try:
        conn = psycopg.connect(dbname=db['NAME'], user=db['USER'], password=db['PASSWORD'],
                               host=db['HOST'] or 'localhost', port=db['PORT'] or 5432,
                               connect_timeout=2, options='-c statement_timeout=2000',
                               application_name='rag-quota-slot', autocommit=True)
        for namespace, subject, count in ((1307001, GLOBAL_KEY, global_cap), (1307002, owner_key(owner), owner_cap)):
            for index in range(count):
                if conn.execute('SELECT pg_try_advisory_lock(%s,%s)', [namespace, _slot_id(scope, subject, index)]).fetchone()[0]:
                    break
            else:
                raise Throttled(wait=10, detail='Concurrent workload limit reached.')
        return conn
    except psycopg.Error:
        if conn is not None:
            conn.close()
        raise QuotaUnavailable() from None
    except BaseException:
        if conn is not None:
            conn.close()
        raise


class _SlotStream:
    def __init__(self, source, conn):
        self.source = iter(source)
        self.conn = conn

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return next(self.source)
        except BaseException:
            self.close()
            raise

    def close(self):
        # Django also closes its original iterator on response.close().
        self.conn.close()


def limit_inflight(scope, owner_setting, global_setting):
    """Wrap synchronous views; streaming slots remain held until close/exhaustion."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(request, *args, **kwargs):
            if request.method != 'POST' or (scope == 'generation_sync' and _INTERNAL_GENERATION.get()) or not enabled():
                return fn(request, *args, **kwargs)
            conn = acquire_slots(scope, identity(request), cap(owner_setting), cap(global_setting))
            transferred = False
            try:
                response = fn(request, *args, **kwargs)
                if getattr(response, 'streaming', False):
                    if response.is_async:
                        response.close()
                        raise QuotaUnavailable()
                    response.streaming_content = _SlotStream(response.streaming_content, conn)
                    transferred = True
                return response
            finally:
                if not transferred:
                    conn.close()
        return wrapped
    return decorate
