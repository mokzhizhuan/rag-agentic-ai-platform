"""No network, Django or model required for these cache/security regressions."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, Mock
from . import performance as p
from ai_frameworks.observability.agent_timing import ToolMeasurement
from ai_frameworks.observability.agent_metrics import safe_event, summarize
from types import SimpleNamespace


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.patch = patch.object(p, 'private_root', return_value=self.root)
        self.patch.start(); self.addCleanup(self.patch.stop)
        self.env = patch.dict(os.environ, {'RAG_AGENT_EMBED_CACHE':'1','RAG_AGENT_CACHE_EPOCH':'test','RAG_AGENT_CACHE_BACKEND':'sqlite'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.compute = Mock(return_value=[1.,2.,3.])

    def get(self, owner='owner-a', query='question', model='model', endpoint='http://local', provider='ollama'):
        with p.capture() as profile, p.agent_embedding(owner):
            result = p.cached_embedding(query, provider, model, endpoint, self.compute)
        return result, profile

    def test_exact_hit(self):
        self.assertEqual(self.get()[1]['embedding_cache'],'miss')
        self.assertEqual(self.get()[1]['embedding_cache'],'hit')
        self.compute.assert_called_once_with('question')

    def test_owner_model_endpoint_query_epoch_separation(self):
        for args in ({},{'owner':'owner-b'},{'model':'other'},{'endpoint':'http://other'},{'query':'other'}):
            self.assertEqual(self.get(**args)[1]['embedding_cache'],'miss')
        with patch.dict(os.environ,{'RAG_AGENT_CACHE_EPOCH':'new'}):
            self.assertEqual(self.get()[1]['embedding_cache'],'miss')
        self.assertEqual(self.compute.call_count,6)

    def test_disabled_and_nonlocal_never_cache(self):
        with patch.dict(os.environ,{'RAG_AGENT_EMBED_CACHE':'0'}):
            self.assertEqual(self.get()[1]['embedding_cache'],'disabled')
        self.assertEqual(self.get(provider='openai')[1]['embedding_cache'],'disabled')
        self.assertFalse((self.root/'embeddings.sqlite3').exists())

    def test_unscoped_retrieval_never_cache(self):
        with p.capture() as profile:
            p.cached_embedding('question','ollama','model','url',self.compute)
        self.assertEqual(profile['embedding_cache'],'disabled')
        self.assertFalse((self.root/'embeddings.sqlite3').exists())

    def test_expiry_and_clock_reversal(self):
        key=b'key'; p.store(self.root,key,[1.],100)
        self.assertEqual(p.lookup(self.root,key,219.999),[1.])
        self.assertIsNone(p.lookup(self.root,key,220))
        self.assertIsNone(p.lookup(self.root,key,99))

    def test_capacity_and_expired_cleanup(self):
        for i in range(p.CAPACITY+3): p.store(self.root,bytes([i]),[1.],100+i/100)
        with sqlite3.connect(self.root/'embeddings.sqlite3') as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM vectors').fetchone()[0],p.CAPACITY)
        self.assertIsNone(p.lookup(self.root,b'\0',101))
        p.store(self.root,b'new',[1.],1000)
        with sqlite3.connect(self.root/'embeddings.sqlite3') as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM vectors').fetchone()[0],1)

    def test_no_raw_query_or_owner_on_disk(self):
        self.get(query='private unique question')
        data=(self.root/'embeddings.sqlite3').read_bytes()
        self.assertNotIn(b'private unique question',data); self.assertNotIn(b'owner-a',data)

    def test_mutable_result_isolation(self):
        self.get(); value,_=self.get(); value[0]=99
        self.assertEqual(self.get()[0],[1.,2.,3.])

    def test_failures_not_cached(self):
        self.compute.side_effect=ValueError('private')
        with self.assertRaises(ValueError): self.get()
        self.compute.side_effect=None
        self.assertEqual(self.get()[1]['embedding_cache'],'miss')

    def test_invalid_vectors_not_cached(self):
        for value in ([0.],[float('nan')],[True],[1.]*(p.MAX_DIMENSIONS+1)):
            with self.assertRaises(ValueError): p.store(self.root,b'key',value,100)
        self.assertFalse((self.root/'embeddings.sqlite3').exists())

    def test_corrupt_cache_falls_back(self):
        (self.root/'embeddings.sqlite3').write_bytes(b'not sqlite')
        result,profile=self.get()
        self.assertEqual(result,[1.,2.,3.]); self.assertEqual(profile['embedding_cache'],'unavailable')

    def test_no_tmpfs_falls_back(self):
        with patch.object(p,'private_root',return_value=None):
            self.assertEqual(self.get()[1]['embedding_cache'],'unavailable')

    def test_credential_rejected_before_inference(self):
        with self.assertRaises(ValueError): self.get(query='sk-proj-'+'x'*40)
        self.compute.assert_not_called()

    def test_profile_allowlist(self):
        self.assertEqual(p.safe_profile({'embedding_ms':1.234,'mcp_rpc_ms':True,'vector_query_ms':float('nan'),'django_setup_ms':180001,'embedding_cache':'hit','query':'private'}),{'embedding_ms':1.23,'embedding_cache':'hit'})

    def test_nested_contexts_and_tool_measurement(self):
        with p.capture() as outer:
            p.record(embedding_ms=1)
            def tool(): p.record(embedding_ms=2,embedding_cache='hit'); return 5
            measurement=ToolMeasurement(tool)
            self.assertEqual(measurement(),5)
            self.assertEqual(measurement.metadata()['embedding_ms'],2)
            self.assertEqual(outer,{'embedding_ms':1})
        self.assertFalse(p.recording())

    def test_sidecar_cleanup_and_no_parent_override(self):
        path=p.child_profile_file(self.root)
        path.write_text(json.dumps({'embedding_ms':2,'mcp_rpc_ms':99,'query':'private'}))
        with p.capture() as profile:
            p.record(mcp_rpc_ms=5); p.collect_child_profile(path)
        self.assertEqual(profile,{'mcp_rpc_ms':5,'embedding_ms':2}); self.assertFalse(path.exists())

    def test_sidecar_oversize_ignored(self):
        path=p.child_profile_file(self.root);path.write_bytes(b'x'*4097)
        with p.capture() as profile:p.collect_child_profile(path)
        self.assertEqual(profile,{});self.assertFalse(path.exists())

    def test_legacy_metrics_no_fake_timing(self):
        event=SimpleNamespace(sequence=1,payload={'node':'multi_knowledge','tool':'knowledge_search','tool_status':'success','embedding_ms':5,'embedding_cache':'hit'})
        self.assertNotIn('embedding_cache',safe_event(event))
        event.payload['tool_dispatched']=True
        self.assertEqual(safe_event(event)['embedding_cache'],'hit')

    def test_empty_summary_cache(self):
        self.assertEqual(summarize([])['embedding_cache'],{})
        self.assertEqual(summarize([])['performance_stages'],{})

    def test_poll_interval_is_bounded(self):
        for invalid in ('nan','inf','-1','0.1','100','abc',None): self.assertEqual(p.poll_interval(invalid),2)
        for valid in ('0.5','1','2','5'): self.assertEqual(p.poll_interval(valid),float(valid))

    def test_hit_never_records_inference(self):
        first=self.get()[1]; second=self.get()[1]
        self.assertIn('embedding_inference_ms',first); self.assertIn('embedding_cache_lookup_ms',first)
        self.assertNotIn('embedding_inference_ms',second); self.assertIn('embedding_cache_lookup_ms',second)

    def test_cache_never_crosses_unvalidated_owner(self):
        with self.assertRaises(ValueError):
            self.get(owner='owner-a\n')
        self.compute.assert_not_called()


@unittest.skipUnless(os.name=='posix' and Path('/dev/shm').is_dir(), 'Linux shared memory required')
class SharedCacheProcessTests(unittest.TestCase):
    def test_real_child_reuses_parent_embedding(self):
        import subprocess
        import sys
        from uuid import uuid4
        epoch=str(uuid4())
        with patch.dict(os.environ,{'RAG_AGENT_EMBED_CACHE':'1','RAG_AGENT_CACHE_EPOCH':epoch,'RAG_AGENT_CACHE_BACKEND':'sqlite'}):
            root=p.private_root()
            self.assertIsNotNone(root)
            with p.capture() as first, p.agent_embedding('owner-a'):
                self.assertEqual(p.cached_embedding('synthetic','ollama','model','url',lambda _: [1.,2.]),[1.,2.])
            self.assertEqual(first['embedding_cache'],'miss')
            code="""from ai_frameworks.langgraph_agent import performance as p
import json
def fail(_): raise AssertionError('unexpected inference')
with p.capture() as profile, p.agent_embedding('owner-a'):
    result=p.cached_embedding('synthetic','ollama','model','url',fail)
print(json.dumps({'result':result,'profile':profile}))
"""
            env={'RAG_MCP_PARENT_PID':str(os.getpid()),'RAG_MCP_PERF_DIR':str(root),
                 'RAG_AGENT_EMBED_CACHE':'1','RAG_AGENT_CACHE_EPOCH':epoch,'PYTHONDONTWRITEBYTECODE':'1'}
            result=subprocess.run([sys.executable,'-B','-c',code],cwd=Path(__file__).resolve().parents[2],env=env,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            decoded=json.loads(result.stdout)
            self.assertEqual(decoded['result'],[1.,2.]);self.assertEqual(decoded['profile']['embedding_cache'],'hit')
