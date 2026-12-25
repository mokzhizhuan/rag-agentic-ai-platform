"""Provider cooldowns shared between workers, with one probe when a cooldown ends.

Redis holds only counters under a hashed key. If Redis is unavailable each
process keeps its own counters, so calls continue and the worst case is that
several workers probe the same failing provider.
"""
import hashlib
import logging
import os
from functools import lru_cache
from time import monotonic
from uuid import uuid4

log = logging.getLogger(__name__)
PREFIX = "rag-phase13:route:"   # The bundled cache only grants keys under rag-phase13:.
THRESHOLD, COOLDOWN, MAX_COOLDOWN = 2, 30, 300
LEASE = 100                     # Longer than the longest allowed call, so a probe is never doubled.
KEEP = 900
RETRY_REDIS = 5

_ACQUIRE = """
local t = redis.call('TIME'); local now = t[1] * 1000 + math.floor(t[2] / 1000)
local untilms = tonumber(redis.call('HGET', KEYS[1], 'until') or '0')
if untilms == 0 then return {1, 0} end
if now < untilms then return {0, untilms - now} end
local lease = tonumber(redis.call('HGET', KEYS[1], 'lease') or '0')
if now < lease then return {0, lease - now} end
redis.call('HSET', KEYS[1], 'lease', now + tonumber(ARGV[1]), 'probe', ARGV[2])
return {2, 0}
"""
_REPORT = """
if ARGV[1] == 'ok' then redis.call('DEL', KEYS[1]); return 0 end
local t = redis.call('TIME'); local now = t[1] * 1000 + math.floor(t[2] / 1000)
if redis.call('HGET', KEYS[1], 'probe') == ARGV[2] then redis.call('HDEL', KEYS[1], 'lease', 'probe') end
if ARGV[1] == 'release' then return 0 end
local failures = tonumber(redis.call('HGET', KEYS[1], 'failures') or '0') + 1
redis.call('HSET', KEYS[1], 'failures', failures)
local wait = tonumber(ARGV[4])
if wait == 0 and failures >= tonumber(ARGV[3]) then wait = tonumber(ARGV[5]) end
if wait > 0 then redis.call('HSET', KEYS[1], 'until', now + wait) end
redis.call('PEXPIRE', KEYS[1], ARGV[6])
return failures
"""


def route_key(name, model, endpoint, credential="default"):
    """credential is a label chosen by the operator, never a key or part of one."""
    text = "\0".join((endpoint, name, model, credential))
    return PREFIX + hashlib.sha256(text.encode()).hexdigest()[:32]


class LocalHealth:
    """The same rules inside one process."""

    def __init__(self):
        self.rows = {}

    def acquire(self, key, probe):
        row, now = self.rows.get(key), monotonic()
        if not row or not row["until"]:
            return "open"
        if now < max(row["until"], row["lease"]):
            return None
        row.update(lease=now + LEASE, probe=probe)
        return "probe"

    def report(self, key, outcome, probe, wait=0):
        if outcome == "ok":
            self.rows.pop(key, None)
            return
        row = self.rows.setdefault(key, dict(failures=0, until=0, lease=0, probe=None))
        if row["probe"] == probe:
            row.update(lease=0, probe=None)
        if outcome == "release":
            return
        row["failures"] += 1
        if wait or row["failures"] >= THRESHOLD:
            row["until"] = monotonic() + (wait or COOLDOWN)


class SharedHealth:
    def __init__(self, client):
        self.client, self.local, self.offline_until = client, LocalHealth(), 0

    def _eval(self, script, key, *args):
        import redis
        if monotonic() < self.offline_until:
            return None
        try:
            return self.client.eval(script, 1, key, *args)
        except (redis.exceptions.RedisError, OSError) as exc:
            self.offline_until = monotonic() + RETRY_REDIS
            log.warning("Shared route health unavailable, using this process only: %s", type(exc).__name__)
            return None

    def acquire(self, key, probe):
        result = self._eval(_ACQUIRE, key, LEASE * 1000, probe)
        if result is None:
            return self.local.acquire(key, probe)
        return {1: "open", 2: "probe"}.get(int(result[0]))

    def report(self, key, outcome, probe, wait=0):
        self.local.report(key, outcome, probe, wait)
        self._eval(_REPORT, key, outcome, probe, THRESHOLD, int(wait * 1000), COOLDOWN * 1000, KEEP * 1000)


def token():
    return uuid4().hex


@lru_cache(maxsize=1)
def default_health():
    if os.getenv("RAG_SHARED_ROUTE_HEALTH", "0") != "1":
        return LocalHealth()
    import redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry
    return SharedHealth(redis.Redis(host="redis-cache", port=6379, db=0, socket_connect_timeout=0.2,
                                    socket_timeout=0.2, retry=Retry(NoBackoff(), 0), max_connections=8))
