"""Bounded local agent embedding reuse and allowlisted operation profiling.

Cache is per parent process, on Linux tmpfs only, never contains raw queries
or retrieved passages. A trusted one-shot MCP child shares that parent's cache.
"""
import atexit
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import struct
import tempfile
import threading
import time

from .security import safe_owner, safe_text

CAPACITY = 64
TTL_SECONDS = 120
MAX_DIMENSIONS = 4096
TIMINGS = frozenset({'mcp_spawn_ms', 'mcp_discovery_ms', 'mcp_rpc_ms', 'scope_recheck_ms',
                     'django_setup_ms', 'embedding_ms', 'embedding_inference_ms', 'embedding_cache_lookup_ms',
                     'retriever_import_ms', 'vector_query_ms', 'scope_query_ms'})
CACHE_STATES = frozenset({'hit', 'miss', 'disabled', 'unavailable'})
_profile = ContextVar('agent_performance_profile', default=None)
_owner = ContextVar('agent_embedding_owner', default=None)
_lock = threading.Lock()
_root = None
_root_pid = None


def safe_profile(value):
    if type(value) is not dict:
        return {}
    result = {k: round(v, 2) for k, v in value.items() if k in TIMINGS and type(v) in (int, float)
              and 0 <= v <= 180000 and math.isfinite(v)}
    if type(value.get('embedding_cache')) is str and value['embedding_cache'] in CACHE_STATES:
        result['embedding_cache'] = value['embedding_cache']
    return result


@contextmanager
def capture():
    values = {}
    token = _profile.set(values)
    try:
        yield values
    finally:
        _profile.reset(token)


def recording():
    return _profile.get() is not None


def record(**values):
    target = _profile.get()
    if target is not None:
        target.update(safe_profile(values))


@contextmanager
def measured(key):
    started = time.monotonic()
    try:
        yield
    finally:
        record(**{key: (time.monotonic()-started)*1000})


@contextmanager
def agent_embedding(owner):
    token = _owner.set(safe_owner(owner))
    try:
        yield
    finally:
        _owner.reset(token)


def _valid_dir(path):
    p = Path(path)
    s = p.lstat()
    if p.parent != Path('/dev/shm') or not p.name.startswith('rag-agent-perf-') or not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or stat.S_IMODE(s.st_mode) != 0o700:
        raise ValueError('Invalid private cache directory.')
    return p


def private_root():
    global _root, _root_pid
    if os.name != 'posix' or not Path('/dev/shm').is_dir():
        return None
    try:
        child = os.environ.get('RAG_MCP_PARENT_PID')
        if child is not None:
            if int(child) != os.getppid():
                return None
            inherited = os.environ.get('RAG_MCP_PERF_DIR')
            return _valid_dir(inherited) if inherited else None
        with _lock:
            if _root_pid != os.getpid() or _root is None:
                p = Path(tempfile.mkdtemp(prefix='rag-agent-perf-', dir='/dev/shm'))
                _root, _root_pid = p, os.getpid()
                pid = _root_pid
                atexit.register(lambda: shutil.rmtree(p, ignore_errors=True) if os.getpid() == pid else None)
            return _valid_dir(_root)
    except (OSError, ValueError, TypeError):
        return None


def poll_interval(value):
    try:
        interval = float(value)
    except (ValueError, TypeError, OverflowError):
        return 2.0
    return interval if 0.5 <= interval <= 5 else 2.0


def cache_enabled():
    return os.getenv('RAG_AGENT_EMBED_CACHE', '0') == '1'


def _key(owner, provider, model, endpoint, query):
    # Exact query identity; no semantic approximation. Epoch supports explicit
    # invalidation when a model tag is replaced in place.
    return hashlib.sha256(json.dumps([owner, provider, model, endpoint, os.getenv('RAG_AGENT_CACHE_EPOCH', '1'), query],
                                    ensure_ascii=True, separators=(',', ':')).encode()).digest()


def _vector(value):
    if type(value) not in (list, tuple) or not 0 < len(value) <= MAX_DIMENSIONS or any(type(v) not in (int, float) or not math.isfinite(v) for v in value) or not any(value):
        raise ValueError('Invalid cache vector.')
    return struct.pack(f'!{len(value)}d', *value)


def _connect(root):
    conn = sqlite3.connect(root / 'embeddings.sqlite3', timeout=0.2)
    try:
        conn.execute('PRAGMA page_size=4096')
        conn.execute('PRAGMA max_page_count=1024')
        conn.execute('PRAGMA secure_delete=ON')
        conn.execute('CREATE TABLE IF NOT EXISTS vectors (key BLOB PRIMARY KEY, created REAL NOT NULL, value BLOB NOT NULL)')
        return conn
    except Exception:
        conn.close()
        raise


def lookup(root, key, now):
    conn = _connect(root)
    try:
        with conn:
            row = conn.execute('SELECT created,value FROM vectors WHERE key=?', (key,)).fetchone()
            if row is None:
                return None
            if not 0 <= now-row[0] < TTL_SECONDS:
                conn.execute('DELETE FROM vectors WHERE key=?', (key,))
                return None
            raw = row[1]
            if not 0 < len(raw) <= MAX_DIMENSIONS*8 or len(raw)%8:
                return None
            values = list(struct.unpack(f'!{len(raw)//8}d', raw))
            _vector(values)
            return values
    finally:
        conn.close()


def store(root, key, value, now):
    raw = _vector(value)
    conn = _connect(root)
    try:
        with conn:
            conn.execute('DELETE FROM vectors WHERE created<=? OR created>?', (now-TTL_SECONDS, now))
            conn.execute('INSERT OR REPLACE INTO vectors VALUES (?,?,?)', (key, now, raw))
            conn.execute('DELETE FROM vectors WHERE key IN (SELECT key FROM vectors ORDER BY created DESC,key DESC LIMIT -1 OFFSET ?)', (CAPACITY,))
    finally:
        conn.close()


def _sqlite_cached_embedding(query, provider, model, endpoint, compute):
    owner = _owner.get()
    root = private_root() if owner and provider == 'ollama' and cache_enabled() else None
    if root is None:
        record(embedding_cache='unavailable' if owner and provider == 'ollama' and cache_enabled() else 'disabled')
        with measured('embedding_ms'), measured('embedding_inference_ms'):
            return compute(query)
    query = safe_text(query, 1000)
    key = _key(owner, provider, model, endpoint, query)
    with measured('embedding_ms'):
        try:
            with measured('embedding_cache_lookup_ms'):
                value = lookup(root, key, time.monotonic())
        except (OSError, sqlite3.Error, ValueError, OverflowError, struct.error):
            value = None
        if value is not None:
            record(embedding_cache='hit')
            return value
        record(embedding_cache='miss')
        with measured('embedding_inference_ms'):
            value = compute(query)
        try:
            store(root, key, value, time.monotonic())
        except (OSError, sqlite3.Error, ValueError, OverflowError, struct.error):
            record(embedding_cache='unavailable')
        return value


def cached_embedding(query, provider, model, endpoint, compute):
    if (os.getenv('RAG_AGENT_CACHE_BACKEND', 'sqlite') != 'redis'
            or not _owner.get() or provider != 'ollama' or not cache_enabled()):
        return _sqlite_cached_embedding(query, provider, model, endpoint, compute)

    # Keep the existing trusted-child/private-root eligibility check.
    if private_root() is None:
        return _sqlite_cached_embedding(query, provider, model, endpoint, compute)

    from . import redis_cache
    query = safe_text(query, 1000)
    key = _key(_owner.get(), provider, model, endpoint, query)
    with measured('embedding_ms'):
        try:
            with measured('embedding_cache_lookup_ms'):
                value = redis_cache.lookup(key, TTL_SECONDS)
        except redis_cache.CacheUnavailable:
            # Do not retry inference; fallback owns the single computation.
            return _sqlite_cached_embedding(query, provider, model, endpoint, compute)
        if value is not None:
            record(embedding_cache='hit')
            return value
        record(embedding_cache='miss')
        with measured('embedding_inference_ms'):
            value = compute(query)
        try:
            redis_cache.store(key, value, TTL_SECONDS, CAPACITY)
        except (redis_cache.CacheUnavailable, ValueError, OverflowError, struct.error):
            # Reuse the already-computed vector if Redis write failed.
            try:
                root = private_root()
                if root is None:
                    raise ValueError('No private fallback')
                store(root, key, value, time.monotonic())
            except (OSError, sqlite3.Error, ValueError, OverflowError, struct.error):
                record(embedding_cache='unavailable')
        return value


def child_profile_file(root):
    if root is None:
        return None
    try:
        fd, name = tempfile.mkstemp(prefix='profile-', dir=root)
        os.close(fd)
        return Path(name)
    except OSError:
        return None


def write_child_profile(values):
    try:
        root = private_root()
        path = Path(os.environ['RAG_MCP_PERF_PROFILE'])
        if root is not None and path.parent == root and path.name.startswith('profile-') and stat.S_ISREG(path.lstat().st_mode):
            path.write_text(json.dumps(safe_profile(values)), encoding='utf-8')
    except (OSError, KeyError, ValueError):
        pass


def collect_child_profile(path):
    if path is None:
        return
    try:
        with path.open('rb') as stream:
            data = stream.read(4097)
        if len(data) <= 4096:
            values = safe_profile(json.loads(data))
            record(**{k:v for k,v in values.items() if k in {'django_setup_ms','scope_query_ms','embedding_ms','embedding_inference_ms','embedding_cache_lookup_ms','retriever_import_ms','vector_query_ms','embedding_cache'}})
    except (OSError, ValueError, UnicodeError):
        pass
    finally:
        try:
            path.unlink()
        except OSError:
            pass
