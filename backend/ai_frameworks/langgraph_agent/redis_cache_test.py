"""Deterministic tests: no network, credentials, database or inference."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from . import performance as p, redis_cache as r


class RedisCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {'RAG_AGENT_EMBED_CACHE':'1', 'RAG_AGENT_CACHE_BACKEND':'redis', 'RAG_AGENT_CACHE_EPOCH':'test'})
        env.start(); self.addCleanup(env.stop)
        root = patch.object(p, 'private_root', return_value=self.root)
        root.start(); self.addCleanup(root.stop)
        self.compute = Mock(return_value=[1., 2.])
        self.data = {}
        read = patch.object(r, 'lookup', side_effect=lambda key, ttl: self.data.get(key))
        write = patch.object(r, 'store', side_effect=lambda key, value, ttl, cap: self.data.__setitem__(key, list(value)))
        self.read = read.start(); self.write = write.start()
        self.addCleanup(read.stop); self.addCleanup(write.stop)

    def get(self, owner='owner-a', query='question', provider='ollama', model='model', endpoint='url'):
        with p.agent_embedding(owner), p.capture() as profile:
            value = p.cached_embedding(query, provider, model, endpoint, self.compute)
        return value, profile

    def test_shared_hit_and_key_separation(self):
        self.assertEqual(self.get()[1]['embedding_cache'], 'miss')
        self.assertEqual(self.get()[1]['embedding_cache'], 'hit')
        for kwargs in ({'owner':'owner-b'}, {'query':'other'}, {'model':'other'}, {'endpoint':'other'}):
            self.assertEqual(self.get(**kwargs)[1]['embedding_cache'], 'miss')
        with patch.dict(os.environ, {'RAG_AGENT_CACHE_EPOCH':'other'}):
            self.assertEqual(self.get()[1]['embedding_cache'], 'miss')
        self.assertEqual(self.compute.call_count, 6)
        self.assertEqual(self.write.call_args.args[2:], (120, 64))

    def test_disabled_nonlocal_and_unscoped_never_use_redis(self):
        self.get(provider='openai')
        with patch.dict(os.environ, {'RAG_AGENT_EMBED_CACHE':'0'}): self.get()
        p.cached_embedding('question','ollama','model','url',self.compute)
        self.read.assert_not_called(); self.write.assert_not_called()

    def test_invalid_owner_query_rejected(self):
        with self.assertRaises(ValueError): self.get(owner='owner-a\n')
        with self.assertRaises(ValueError): self.get(query='sk-proj-'+'x'*40)
        self.compute.assert_not_called(); self.read.assert_not_called()

    def test_read_outage_falls_back_to_sqlite(self):
        self.read.side_effect = r.CacheUnavailable()
        self.assertEqual(self.get()[1]['embedding_cache'], 'miss')
        self.assertEqual(self.get()[1]['embedding_cache'], 'hit')
        self.compute.assert_called_once()
        self.write.assert_not_called()

    def test_write_outage_does_not_repeat_inference(self):
        self.write.side_effect = r.CacheUnavailable()
        self.assertEqual(self.get()[0], [1.,2.])
        self.compute.assert_called_once()
        self.read.side_effect = r.CacheUnavailable()
        self.assertEqual(self.get()[1]['embedding_cache'], 'hit')
        self.compute.assert_called_once()

    def test_no_private_root_never_uses_redis(self):
        with patch.object(p,'private_root',return_value=None):
            self.assertEqual(self.get()[1]['embedding_cache'],'unavailable')
        self.read.assert_not_called()

    def test_provider_error_is_not_cached(self):
        self.compute.side_effect = RuntimeError('synthetic')
        with self.assertRaises(RuntimeError): self.get()
        self.write.assert_not_called()


class AdapterTests(unittest.TestCase):
    def test_binary_codec_and_invalid_vectors(self):
        key = b'k'*32
        with patch.object(r,'_eval',return_value=p._vector([1.,2.])) as call:
            self.assertEqual(r.lookup(key,120),[1.,2.])
            self.assertEqual(call.call_args.args[1:],(key.hex(),120000))
        for raw in (b'x', b'', p._vector([1.]) * (p.MAX_DIMENSIONS+1), bytes(8)):
            with patch.object(r,'_eval',return_value=raw):
                with self.assertRaises(r.CacheUnavailable): r.lookup(key,120)
        with patch.object(r,'_eval') as call:
            with self.assertRaises(ValueError): r.store(key,[float('nan')],120,64)
            call.assert_not_called()

    def test_store_binary_and_limits(self):
        with patch.object(r,'_eval') as call:
            r.store(b'k'*32,[1.,2.],120,64)
            self.assertEqual(call.call_args.args[1:],(('6b'*32),p._vector([1.,2.]),120000,64))
