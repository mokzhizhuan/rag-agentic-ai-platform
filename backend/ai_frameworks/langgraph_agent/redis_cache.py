"""Optional shared embedding cache. No raw owner/query or pickle payloads.

A single bounded hash per namespace is updated atomically by Redis Lua.
Each value carries its own server-clock timestamp; reading never renews TTL.
"""
from functools import lru_cache
import struct

NAMESPACE = 'rag-phase13:embedding:v1'

_LOOKUP = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local v = redis.call('HGET', KEYS[1], ARGV[1])
if not v then return false end
local stamp = tonumber(string.sub(v, 1, 13))
if not stamp or string.sub(v, 14, 14) ~= ':' or now < stamp or now - stamp >= tonumber(ARGV[2]) then
    redis.call('HDEL', KEYS[1], ARGV[1])
    return false
end
return string.sub(v, 15)
"""
_STORE = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local ttl = tonumber(ARGV[3])
local cap = tonumber(ARGV[4])
local entries = redis.call('HGETALL', KEYS[1])
local keep = {}
for i = 1, #entries, 2 do
    local k, v = entries[i], entries[i+1]
    local stamp = tonumber(string.sub(v, 1, 13))
    if k == ARGV[1] or not stamp or string.sub(v, 14, 14) ~= ':' or now < stamp or now-stamp >= ttl then
        redis.call('HDEL', KEYS[1], k)
    else
        table.insert(keep, {k, stamp})
    end
end
table.sort(keep, function(a,b) if a[2] == b[2] then return a[1] < b[1] end return a[2] < b[2] end)
for i = 1, #keep-cap+1 do redis.call('HDEL', KEYS[1], keep[i][1]) end
redis.call('HSET', KEYS[1], ARGV[1], string.format('%013.0f:', now) .. ARGV[2])
redis.call('PEXPIRE', KEYS[1], ttl)
return 1
"""


class CacheUnavailable(Exception):
    """Optional cache failed; no provider call should be repeated."""


@lru_cache(maxsize=1)
def client():
    import redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry
    return redis.Redis(host='redis-cache', port=6379, db=0,
                       socket_connect_timeout=0.2, socket_timeout=0.2,
                       retry=Retry(NoBackoff(), 0), max_connections=4)


def _eval(script, *args):
    try:
        import redis
    except ImportError as exc:
        raise CacheUnavailable('Redis dependency unavailable') from exc
    try:
        return client().eval(script, 1, NAMESPACE, *args)
    except (redis.exceptions.RedisError, OSError) as exc:
        raise CacheUnavailable('Redis cache unavailable') from exc


def lookup(key, ttl_seconds):
    from .performance import MAX_DIMENSIONS, _vector
    raw = _eval(_LOOKUP, key.hex(), ttl_seconds * 1000)
    if raw is None:
        return None
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_DIMENSIONS * 8 or len(raw) % 8:
        raise CacheUnavailable('Invalid Redis vector')
    values = list(struct.unpack(f'!{len(raw)//8}d', raw))
    try:
        _vector(values)
    except (ValueError, OverflowError, struct.error) as exc:
        raise CacheUnavailable('Invalid Redis vector') from exc
    return values


def store(key, value, ttl_seconds, capacity):
    from .performance import _vector
    raw = _vector(value)
    _eval(_STORE, key.hex(), raw, ttl_seconds * 1000, capacity)
