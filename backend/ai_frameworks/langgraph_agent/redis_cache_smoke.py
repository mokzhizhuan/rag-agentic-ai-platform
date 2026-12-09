"""Local-only live acceptance; run seed then peer with the same UUID.
No private documents, paid providers, or application data deletion.
"""
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import sys
import tempfile
import time
from unittest.mock import patch
from uuid import UUID

from . import performance as p, redis_cache as r


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ('seed','peer'):
        raise SystemExit('Usage: python -m ai_frameworks.langgraph_agent.redis_cache_smoke seed|peer UUID')
    mode, run = sys.argv[1], UUID(sys.argv[2]).hex
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    import django
    django.setup()
    from django.core.cache import caches
    from knowledge.embeddings import config, embed
    import redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry
    provider, model = config()
    require(provider == 'ollama', 'Only local Ollama is allowed')
    endpoint = os.getenv('OLLAMA_BASE_URL','http://host.docker.internal:11434').rstrip('/')
    owner = 'phase13-cache-' + run
    query = 'Synthetic phase13 Redis comparison ' + run
    r.NAMESPACE = 'rag-phase13:smoke:' + run
    alias_key = 'smoke:' + run
    os.environ['RAG_AGENT_EMBED_CACHE'] = '1'
    os.environ['RAG_AGENT_CACHE_EPOCH'] = 'smoke-' + run
    os.environ['RAG_AGENT_CACHE_BACKEND'] = 'redis'
    c = r.client()
    require(c.ping(), 'Redis ping failed')
    require(p.private_root() is not None, 'Private tmpfs unavailable')
    cache = caches['phase13_shared']
    calls = 0

    def compute(q):
        nonlocal calls
        calls += 1
        return embed([q])[0]

    def forbidden(_):
        raise RuntimeError('Expected cache hit, not inference')

    def sample(fn, who=owner, q=query, model_name=model, url=endpoint):
        with p.agent_embedding(who), p.capture() as profile:
            start = time.perf_counter()
            vector = p.cached_embedding(q, provider, model_name, url, fn)
            ms = (time.perf_counter() - start) * 1000
        return vector, profile.get('embedding_cache'), ms

    def digest(v):
        return hashlib.sha256(p._vector(v)).hexdigest()

    if mode == 'peer':
        try:
            vector, state, ms = sample(forbidden)
            require(state == 'hit', 'Cross-container Redis miss')
            require(cache.get(alias_key) == {'run':run,'value':digest(vector)}, 'Django alias not shared')
            print(json.dumps({'status':'pass','mode':'peer','cache_hit':True,'django_alias_shared':True,'vector_sha256':digest(vector),'lookup_ms':ms}))
        finally:
            # Remove only this run's synthetic keys. No flush/scan.
            cache.delete(alias_key)
            c.delete(r.NAMESPACE)
        return

    try:
        # ACL negative checks are non-mutating.
        for command in (lambda: c.get('outside-phase13'), lambda: c.config_get('maxmemory')):
            try:
                command()
            except redis.exceptions.NoPermissionError:
                pass
            else:
                raise RuntimeError('Redis ACL unexpectedly permits restricted command')
        # Exercise real capacity and TTL on an isolated namespace.
        for i in range(p.CAPACITY+3):
            r.store(hashlib.sha256(str(i).encode()).digest(), [1.,2.], p.TTL_SECONDS, p.CAPACITY)
        require(c.hlen(r.NAMESPACE) == p.CAPACITY, 'Capacity failed')
        c.delete(r.NAMESPACE)
        key = hashlib.sha256(b'expiry').digest()
        r.store(key,[1.,2.],1,p.CAPACITY)
        require(r.lookup(key,1) == [1.,2.], 'TTL initial read failed')
        time.sleep(1.1)
        require(r.lookup(key,1) is None, 'TTL expiration failed')
        # Per-entry expiry even while another entry refreshes the hash TTL.
        r.store(key,[1.,2.],1,p.CAPACITY)
        time.sleep(.65)
        other = hashlib.sha256(b'other').digest()
        r.store(other,[1.,2.],1,p.CAPACITY)
        time.sleep(.55)
        require(r.lookup(key,1) is None and r.lookup(other,1) == [1.,2.], 'Per-entry TTL failed')
        c.delete(r.NAMESPACE)
        # Real connection refusal, not an interruption of the running Redis service.
        bad = redis.Redis(host='127.0.0.1',port=1,socket_connect_timeout=.2,socket_timeout=.2,retry=Retry(NoBackoff(),0))
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp, patch.object(p,'private_root',return_value=Path(tmp)), patch.object(r,'client',return_value=bad):
            v, state, _ = sample(lambda _: [1.,2.], q='synthetic fallback')
            require(state=='miss' and v==[1.,2.], 'Fallback miss failed')
            v, state, _ = sample(forbidden, q='synthetic fallback')
            require(state=='hit' and v==[1.,2.], 'Fallback hit failed')
        bad.close()
        # Warm model, then compare both backends using same synthetic query.
        embed(['Synthetic warmup'])
        uncached = []
        for _ in range(5):
            start = time.perf_counter(); embed([query]); uncached.append((time.perf_counter()-start)*1000)
        with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp, patch.object(p,'private_root',return_value=Path(tmp)), patch.dict(os.environ,{'RAG_AGENT_CACHE_BACKEND':'sqlite'}):
            sv, state, sqlite_miss = sample(compute)
            require(state=='miss','SQLite miss expected')
            sqlite_times=[]
            for _ in range(5):
                v,state,ms=sample(forbidden)
                require(state=='hit' and v==sv,'SQLite hit mismatch')
                sqlite_times.append(ms)
        rv, state, redis_miss = sample(compute)
        require(state=='miss','Redis miss expected')
        redis_times=[]
        for _ in range(5):
            v,state,ms=sample(forbidden)
            require(state=='hit' and v==rv,'Redis hit mismatch')
            redis_times.append(ms)
        _,state,_=sample(lambda _: [1.,2.],who=owner+'-other')
        require(state=='miss','Owner separation failed')
        # Test identity changes without making requests to different models/endpoints.
        for kwargs in ({'model_name':model+'-other'},{'url':endpoint+'/other'},{'q':query+' other'}):
            _,state,_=sample(lambda _: [1.,2.],**kwargs)
            require(state=='miss','Cache key separation failed')
        with patch.dict(os.environ,{'RAG_AGENT_CACHE_EPOCH':'other-'+run}):
            _,state,_=sample(lambda _: [1.,2.])
            require(state=='miss','Epoch separation failed')
        require(calls==2,'Unexpected inference count')
        cache.set(alias_key,{'run':run,'value':digest(rv)},timeout=p.TTL_SECONDS)
        require(cache.get(alias_key)=={'run':run,'value':digest(rv)},'Django alias read failed')
        print(json.dumps({'status':'pass','mode':'seed','provider':provider,'model':model,'dimensions':len(rv),
            'uncached_median_ms':median(uncached),'sqlite_miss_ms':sqlite_miss,'sqlite_hit_median_ms':median(sqlite_times),
            'redis_miss_ms':redis_miss,'redis_hit_median_ms':median(redis_times),'hit_samples_each':5,
            'capacity':p.CAPACITY,'configured_ttl_seconds':p.TTL_SECONDS,'short_ttl_pass':True,'per_entry_ttl_pass':True,
            'owner_key_epoch_pass':True,'connection_refusal_fallback_pass':True,'acl_negative_pass':True,
            'django_alias_local_pass':True,'vector_sha256':digest(rv),'scope':'direct embedding wrapper; no live MCP retrieval'}))
        # Peer must run immediately, before 120s TTL expires.
    except BaseException:
        cache.delete(alias_key)
        c.delete(r.NAMESPACE)
        raise


if __name__ == '__main__':
    main()
