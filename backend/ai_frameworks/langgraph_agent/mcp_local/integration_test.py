"""Docker acceptance: real Django/pgvector, real stdio, synthetic local embeddings.

TransactionTestCase is required because the child uses its own DB connection.
The child receives the active test database name rather than POSTGRES_DB.
No real Ollama model or paid API is required by these tests.
"""
import gc
import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test import TransactionTestCase

from chat.durable_execution import process_one, drive
from chat.durable_models import AgentRun
from chat.multi_execution import drive_multi
from knowledge.models import KnowledgeDocument, KnowledgeChunk
from ..advanced.controller import Controller
from ..multi.engine import Team
from .client import child_env, call_tool, verify_scope, ROOT
from .protocol import MCPError
from core.test_people import ADMIN, people, signed_in

MODEL = 'mcp-regression-embed'
A, B = 'mcp-regression-owner-a', 'mcp-regression-owner-b'
STRUCTURED = "Search my knowledge base for Project Atlas's database, authentication service and equipment unit price."
REFINED = 'Which authentication service does Project Atlas use?'
ATLAS = "Search my knowledge base for Project Atlas's equipment cost per unit, then calculate the total cost for 25 units using the retrieved price."


class EmbeddingHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= 65536:
            self.send_error(400); return
        try:
            data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError):
            self.send_error(400); return
        if self.path == '/api/embed' and data.get('model') in (MODEL, MODEL+':latest'):
            self.server.embedding_requests = getattr(self.server, 'embedding_requests', 0) + 1
            inputs = data.get('input')
            count = 1 if isinstance(inputs, str) else len(inputs) if isinstance(inputs, list) else 0
            if not 1 <= count <= 8:
                self.send_error(400); return
            queries = [inputs] if isinstance(inputs, str) else inputs
            payload = {'model': MODEL, 'embeddings': [[0.0, 1.0, 0.0] if q == REFINED else [1.0, 0.0, 0.0] for q in queries]}
        elif self.path == '/api/show':
            payload = {'model': MODEL, 'capabilities': ['embedding'], 'details': {}}
        else:
            self.send_error(404); return
        body = json.dumps(payload).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)


@people(A, B)
class MCPDatabaseTests(TransactionTestCase):
    def setUp(self):
        # Refuse accidental execution against the application database.
        self.assertTrue(str(connection.settings_dict['NAME']).startswith('test_'))
        self.http = ThreadingHTTPServer(('127.0.0.1', 0), EmbeddingHandler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True); self.thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.http.shutdown)
        self.config = patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT': 'mcp', 'EMBEDDING_PROVIDER': 'ollama',
                                              'OLLAMA_EMBED_MODEL': MODEL, 'OLLAMA_BASE_URL': f'http://127.0.0.1:{self.http.server_port}',
                                              'RAG_TOP_K': '2', 'RAG_MIN_SIMILARITY': '0.15'})
        self.config.start(); self.addCleanup(self.config.stop)
        self.a = self.document(A, 'atlas-a.txt', 'Project Atlas — Equipment Inventory. Each equipment unit costs 120 Singapore dollars.')
        self.b = self.document(B, 'atlas-b.txt', 'Project Atlas — Equipment Inventory. Each equipment unit costs 999 Singapore dollars.')
        self.document(A, 'wrong-model.txt', 'Wrong embedding model.', model='other-model')
        self.document(A, 'not-ready.txt', 'Not indexed.', status='processing')

    def document(self, owner, filename, text, *, model=MODEL, status='ready'):
        d = KnowledgeDocument.objects.create(owner_sub=owner, filename=filename, file='synthetic-test.txt',
                byte_size=len(text), status=status, chunk_count=1, embedding_provider='ollama', embedding_model=model)
        KnowledgeChunk.objects.create(document=d, index=0, text=text, embedding=[1.0, 0.0, 0.0])
        return d

    def search(self, owner):
        return call_tool('knowledge_search', {'question': 'Project Atlas equipment cost per unit'}, owner)

    def test_real_child_owner_isolation(self):
        a, b = self.search(A), self.search(B)
        self.assertEqual([p['document_id'] for p in a], [self.a.pk])
        self.assertEqual([p['document_id'] for p in b], [self.b.pk])
        self.assertIn('120 Singapore dollars', a[0]['text']); self.assertIn('999 Singapore dollars', b[0]['text'])
        self.assertNotIn('999', a[0]['text']); self.assertNotIn('120', b[0]['text'])

    def test_no_documents_for_unknown_owner(self):
        self.assertEqual(self.search('mcp-unknown-owner'), [])

    def test_parent_rechecks_owner_and_chunk_text(self):
        result = self.search(A)
        with self.assertRaisesRegex(MCPError, '^mcp_scope_error$'):
            verify_scope(result, B)
        with self.assertRaisesRegex(MCPError, '^mcp_scope_error$'):
            verify_scope([{**result[0], 'text': 'Tampered evidence.'}], A)

    def test_child_database_and_readonly_connection(self):
        import sys
        env = child_env(A, knowledge=True)
        env['DJANGO_SETTINGS_MODULE'] = 'ai_frameworks.langgraph_agent.mcp_local.django_settings'
        code = "import django; django.setup(); from django.db import connection; c=connection.cursor(); c.execute('SELECT current_database(), current_setting(%s)', ['default_transaction_read_only']); print('|'.join(c.fetchone())); c.close()"
        r = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, 'Read-only DB diagnostic failed.')
        self.assertEqual(r.stdout.strip(), f"{connection.settings_dict['NAME']}|on")
        self.assertNotIn('DJANGO_SECRET_KEY', env)
        self.assertNotIn('OPENAI_API_KEY', env)

    def test_durable_grounded_mcp_handoff_and_events(self):
        run = AgentRun.objects.create(owner_sub=A, request_id=uuid4(), objective=ATLAS, mode='multi')
        with patch('chat.multi_execution.drive_multi', side_effect=lambda pk: drive_multi(pk, lambda *a, **kw: Team(*a, **kw, model=lambda *_: '{"question":"Project Atlas equipment cost per unit"}'))):
            self.assertTrue(process_one())
        run.refresh_from_db()
        self.assertEqual(run.status, 'completed', run.error_code)
        self.assertIn('SGD 3,000.00', run.answer); self.assertIn('[1]', run.answer)
        self.assertEqual([p['document_id'] for p in run.sources], [self.a.pk])
        self.assertEqual(run.checkpoint, {})
        events = list(run.events.values_list('payload', flat=True))
        tools = [e for e in events if e.get('tool_transport') == 'mcp']
        self.assertEqual([(e['tool'], e['tool_status']) for e in tools], [('knowledge_search', 'success'), ('calculator', 'success')])
        self.assertNotIn('120 Singapore dollars', repr(events))

    def test_durable_mcp_error_code_without_private_payload(self):
        run = AgentRun.objects.create(owner_sub=A, request_id=uuid4(), objective='Calculate 10 / 0.', mode='multi')
        self.assertTrue(process_one())
        run.refresh_from_db(); self.assertEqual((run.status, run.error_code), ('failed', 'tool_error'))
        events = list(run.events.values_list('payload', flat=True))
        self.assertTrue(any(e.get('tool_transport')=='mcp' and e.get('tool_error_code')=='mcp_tool_error' and e.get('tool_status')=='error' for e in events))
        self.assertNotIn('division by zero', repr(events).lower())

    def test_durable_single_mcp_calculator(self):
        run = AgentRun.objects.create(owner_sub=A, request_id=uuid4(), objective='Calculate 25 * 12', mode='single')
        decisions = iter(['{"action":"tool","name":"calculator","arguments":{"expression":"25*12"}}', '{"action":"final"}'])
        def model(state, purpose):
            return next(decisions) if purpose == 'planning' else 'The result is 300.'
        with patch('chat.durable_execution.drive', side_effect=lambda pk: drive(pk, lambda *a, **kw: Controller(*a, **kw, model=model))):
            self.assertTrue(process_one())
        run.refresh_from_db(); self.assertEqual(run.status, 'completed', run.error_code)
        self.assertEqual(run.answer, 'The result is 300.')
        self.assertTrue(run.events.filter(payload__node='advanced_tool', payload__tool_transport='mcp', payload__tool_status='success').exists())

    def test_advanced_sse_mcp_marker(self):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from chat.views import ask_stream
        req = APIRequestFactory().post('/api/chat/ask-stream/', dict(question='Calculate 25 * 12', provider='ollama', engine='langgraph', mode='advanced'), format='multipart')
        force_authenticate(req, user=signed_in(A))
        with patch('ai_frameworks.langgraph_agent.advanced.controller.model_text', side_effect=['{"action":"tool","name":"calculator","arguments":{"expression":"25*12"}}', '{"action":"final"}', 'The result is 300.']):
            response = ask_stream(req)
            self.assertEqual(response.status_code, 200)
            try:
                raw = b''.join(response.streaming_content).decode('utf-8')
            finally:
                response.close()
        frames = [(frame.splitlines()[0][7:], json.loads(frame.splitlines()[1][6:])) for frame in raw.split('\n\n') if frame]
        self.assertEqual(frames[-1][0], 'done')
        self.assertTrue(any(event == 'graph_node' and p.get('node') == 'advanced_tool' and p.get('tool_transport') == 'mcp' and p.get('tool_status') == 'success' for event, p in frames))

    def manual_atlas(self):
        from chat.durable_views import approval_decision
        from rest_framework.test import APIRequestFactory, force_authenticate
        from core.authentication import TokenUser
        run=AgentRun.objects.create(owner_sub=A,request_id=uuid4(),objective=ATLAS,mode='multi',approval_policy='manual')
        def approve(a):
            req=APIRequestFactory().post('/',{'decision':'approve'},format='json'); force_authenticate(req,user=signed_in(A))
            self.assertEqual(approval_decision(req,run.pk,a.pk).status_code,200)
        with patch('chat.multi_execution.drive_multi',side_effect=lambda pk:drive_multi(pk,lambda *a,**kw:Team(*a,**kw,model=lambda *_:'{"question":"Project Atlas equipment cost per unit"}'))):
            self.assertTrue(process_one())
        run.refresh_from_db(); first=run.approvals.get(status='pending'); self.assertEqual(first.tool,'knowledge_search'); self.assertEqual(run.checkpoint['tool_calls'],0); approve(first)
        self.assertTrue(process_one()); run.refresh_from_db(); second=run.approvals.get(status='pending'); self.assertEqual(second.tool,'calculator'); self.assertEqual(second.arguments,{'expression':'120 * 25'}); self.assertEqual(run.checkpoint['tool_calls'],1)
        return run,second,approve

    def test_manual_grounded_mcp_two_approvals(self):
        run,second,approve=self.manual_atlas(); approve(second); self.assertTrue(process_one()); run.refresh_from_db()
        self.assertEqual(run.status,'completed',run.error_code); self.assertIn('SGD 3,000.00',run.answer); self.assertEqual(run.approvals.filter(status='consumed').count(),2)
        self.assertEqual([s['document_id'] for s in run.sources],[self.a.pk]); self.assertEqual(run.events.filter(payload__tool_transport='mcp',payload__tool_status='success').count(),2)

    def test_manual_grounded_evidence_revoked(self):
        run,second,approve=self.manual_atlas(); approve(second); self.a.delete(); self.assertTrue(process_one()); run.refresh_from_db()
        self.assertEqual((run.status,run.error_code),('failed','approval_evidence_changed')); self.assertFalse(run.events.filter(payload__node='multi_calculation').exists())


    def structured_fixture(self):
        # Two disjoint vectors ensure the initial search and focused rewrite
        # exercise separate real pgvector retrievals with top_k=1.
        top_k = patch.dict(os.environ, {'RAG_TOP_K': '1'})
        top_k.start(); self.addCleanup(top_k.stop)
        KnowledgeChunk.objects.filter(document=self.a).update(text='Project Atlas uses PostgreSQL as its database.')
        other = self.document(A, 'atlas-refined.txt', 'Project Atlas uses Keycloak for authentication. Each equipment unit costs 120 SGD.')
        KnowledgeChunk.objects.filter(document=other).update(embedding=[0.0, 1.0, 0.0])
        foreign = self.document(B, 'atlas-foreign.txt', 'Project Atlas uses Auth0 for authentication. Each equipment unit costs 999 SGD.')
        KnowledgeChunk.objects.filter(document=foreign).update(embedding=[0.0, 1.0, 0.0])
        return other

    def structured_run(self, manual=False):
        return AgentRun.objects.create(owner_sub=A,request_id=uuid4(),objective=STRUCTURED,mode='multi',approval_policy='manual' if manual else 'automatic')

    def structured_decide(self, run, approval, decision='approve'):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from core.authentication import TokenUser
        from chat.durable_views import approval_decision
        req=APIRequestFactory().post('/',{'decision':decision},format='json')
        force_authenticate(req,user=signed_in(A))
        self.assertEqual(approval_decision(req,run.pk,approval.pk).status_code,200)

    def assert_structured_result(self, run, other):
        run.refresh_from_db()
        self.assertEqual(run.status,'completed',run.error_code)
        self.assertIn('PostgreSQL [1]',run.answer); self.assertIn('Keycloak [2]',run.answer)
        self.assertIn('SGD 120 [2]',run.answer); self.assertNotIn('999',run.answer); self.assertNotIn('Auth0',run.answer)
        self.assertEqual([p['document_id'] for p in run.sources],[self.a.pk,other.pk])
        events=list(run.events.filter(payload__node='multi_knowledge').values_list('payload',flat=True))
        self.assertEqual([(e['retrieval_round'],e['retrieval_covered'],e['retrieval_requested'],e['model_call_count']) for e in events],[(1,1,3,0),(2,3,3,0)])
        self.assertEqual(run.checkpoint,{})
        return events

    def test_structured_real_mcp_refinement(self):
        other=self.structured_fixture(); run=self.structured_run()
        self.assertTrue(process_one()); events=self.assert_structured_result(run,other)
        self.assertEqual([e['tool_transport'] for e in events],['mcp','mcp'])

    def test_structured_native_refinement(self):
        other=self.structured_fixture(); run=self.structured_run()
        with patch.dict(os.environ,{'RAG_AGENT_TOOL_TRANSPORT':'native'}):
            self.assertTrue(process_one())
        self.assert_structured_result(run,other)

    def test_structured_manual_refinement_two_approvals(self):
        other=self.structured_fixture(); run=self.structured_run(manual=True)
        self.assertTrue(process_one()); run.refresh_from_db()
        self.assertEqual(run.status,'awaiting_approval'); self.assertEqual(run.checkpoint['tool_calls'],0)
        first=run.approvals.get(status='pending'); self.assertEqual(first.tool,'knowledge_search')
        self.assertEqual(first.arguments,{'question':'Project Atlas database technology, authentication service, equipment cost per unit'})
        self.structured_decide(run,first); self.assertTrue(process_one()); run.refresh_from_db()
        self.assertEqual(run.status,'awaiting_approval'); self.assertEqual(run.checkpoint['tool_calls'],1)
        second=run.approvals.get(status='pending'); self.assertEqual(second.arguments,{'question':REFINED})
        self.assertNotEqual(first.pk,second.pk)
        self.structured_decide(run,second); self.assertTrue(process_one())
        self.assert_structured_result(run,other)
        self.assertEqual(run.approvals.filter(status='consumed').count(),2)

    def test_structured_reject_refinement(self):
        self.structured_fixture(); run=self.structured_run(manual=True)
        self.assertTrue(process_one()); run.refresh_from_db()
        self.structured_decide(run,run.approvals.get(status='pending')); self.assertTrue(process_one()); run.refresh_from_db()
        second=run.approvals.get(status='pending'); self.structured_decide(run,second,'reject'); run.refresh_from_db(); second.refresh_from_db()
        self.assertEqual((run.status,run.error_code,second.status),('failed','approval_rejected','rejected'))
        self.assertIsNone(second.consumed_at); self.assertFalse(process_one())
        self.assertEqual(run.events.filter(payload__node='multi_knowledge').count(),1)

    def test_structured_evidence_rechecked_before_publication(self):
        self.structured_fixture(); run=self.structured_run()
        class RevokingTeam(Team):
            def step(inner,state,node,**kw):
                nxt=super().step(state,node,**kw)
                if node=='verification': self.a.delete()
                return nxt
        with patch('chat.multi_execution.drive_multi',side_effect=lambda pk:drive_multi(pk,RevokingTeam)):
            self.assertTrue(process_one())
        run.refresh_from_db(); self.assertEqual((run.status,run.error_code),('failed','retrieval_evidence_changed'))
        self.assertEqual(run.answer,''); self.assertEqual(run.sources,[])

    def test_security_native_rejects_real_foreign_passage(self):
        from ..advanced.registry import dispatch
        foreign=self.search(B)
        self.assertEqual(foreign[0]['document_id'],self.b.pk)
        with patch.dict(os.environ,{'RAG_AGENT_TOOL_TRANSPORT':'native'}), \
             patch('ai_frameworks.langgraph_agent.advanced.registry.dispatch_native',return_value=foreign):
            with self.assertRaises(MCPError) as error:
                dispatch('knowledge_search',{'question':'Project Atlas price'},A)
        self.assertEqual(error.exception.code,'mcp_scope_error')

    def test_security_native_and_mcp_reject_credential_evidence(self):
        from ..advanced.registry import dispatch
        credential='sk-proj-'+'x'*40
        KnowledgeChunk.objects.filter(document=self.a).update(text='Project Atlas. '+credential)
        with self.assertRaises(MCPError) as error:
            self.search(A)
        self.assertEqual(error.exception.code,'mcp_tool_error')
        self.assertNotIn(credential,str(error.exception))
        with patch.dict(os.environ,{'RAG_AGENT_TOOL_TRANSPORT':'native'}):
            with self.assertRaises(ValueError) as error:
                dispatch('knowledge_search',{'question':'Project Atlas price'},A)
            self.assertNotIn(credential,str(error.exception))

    def test_security_single_rechecks_revoked_evidence_before_publication(self):
        run=AgentRun.objects.create(owner_sub=A,request_id=uuid4(),objective='Search my knowledge base for Project Atlas price',mode='single')
        decisions=iter(['{"action":"tool","name":"knowledge_search","arguments":{"question":"Project Atlas price"}}','{"action":"final"}'])
        def model(state,purpose):
            if purpose=='planning': return next(decisions)
            self.a.delete()
            return 'SGD 120 [1].'
        with patch('chat.durable_execution.drive',side_effect=lambda pk:drive(pk,lambda *a,**kw:Controller(*a,**kw,model=model))):
            self.assertTrue(process_one())
        run.refresh_from_db()
        self.assertEqual((run.status,run.error_code),('failed','retrieval_evidence_changed'))
        self.assertEqual((run.answer,run.sources,run.checkpoint),('',[],{}))
        self.assertTrue(run.events.filter(payload__status='security_denied').exists())

    def test_security_mixed_rechecks_revoked_evidence_before_publication(self):
        run=AgentRun.objects.create(owner_sub=A,request_id=uuid4(),objective=ATLAS,mode='multi')
        class RevokingTeam(Team):
            def step(inner,state,node,**kw):
                nxt=super().step(state,node,**kw)
                if node=='verification': self.a.delete()
                return nxt
        factory=lambda *a,**kw:RevokingTeam(*a,**kw,model=lambda *_:'{"question":"Project Atlas equipment cost per unit"}')
        with patch('chat.multi_execution.drive_multi',side_effect=lambda pk:drive_multi(pk,factory)):
            self.assertTrue(process_one())
        run.refresh_from_db()
        self.assertEqual((run.status,run.error_code),('failed','retrieval_evidence_changed'))
        self.assertEqual((run.answer,run.sources,run.checkpoint),('',[],{}))

    def test_security_stream_rejects_revoked_evidence_before_sources(self):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from core.authentication import TokenUser
        from chat.views import ask_stream
        from chat.models import Conversation
        decisions=iter(['{"action":"tool","name":"knowledge_search","arguments":{"question":"Project Atlas price"}}','{"action":"final"}'])
        def model(state,purpose):
            if purpose=='planning': return next(decisions)
            self.a.delete(); return 'SGD 120 [1].'
        req=APIRequestFactory().post('/api/chat/ask-stream/',dict(question='Search my knowledge base for Project Atlas price',provider='ollama',engine='langgraph',mode='advanced'),format='multipart')
        force_authenticate(req,user=signed_in(A))
        with patch('ai_frameworks.langgraph_agent.advanced.controller.model_text',side_effect=model):
            response=ask_stream(req)
            self.assertEqual(response.status_code,200)
            try: raw=b''.join(response.streaming_content).decode('utf-8')
            finally: response.close()
        frames=[(frame.splitlines()[0][7:],json.loads(frame.splitlines()[1][6:])) for frame in raw.split('\n\n') if frame]
        self.assertEqual(frames[-1][0],'error')
        self.assertFalse(any(event in ('sources','token','done') for event,_ in frames))
        self.assertFalse(Conversation.objects.filter(owner_sub=A).exists())
        self.assertNotIn('SGD 120 [1]',raw)

    def test_performance_cache_across_mcp_children_with_fresh_retrieval(self):
        from ..performance import capture, private_root
        self.assertIsNotNone(private_root(), 'Docker /dev/shm unavailable')
        with patch.dict(os.environ,{'RAG_AGENT_EMBED_CACHE':'1','RAG_AGENT_CACHE_EPOCH':str(uuid4())}):
            with capture() as first: original=self.search(A)
            self.assertEqual(first['embedding_cache'],'miss')
            self.assertIn('django_setup_ms',first); self.assertIn('vector_query_ms',first)
            self.assertIn('embedding_inference_ms',first); self.assertIn('mcp_discovery_ms',first)
            self.assertIn('scope_recheck_ms',first)
            self.assertEqual(self.http.embedding_requests,1)
            KnowledgeChunk.objects.filter(document=self.a).update(text='Project Atlas changed price to 125 SGD.')
            with capture() as second: changed=self.search(A)
            self.assertEqual(second['embedding_cache'],'hit')
            self.assertIn('vector_query_ms',second); self.assertNotIn('embedding_inference_ms',second)
            self.assertNotEqual(original,changed); self.assertIn('125 SGD',changed[0]['text'])
            self.assertEqual(self.http.embedding_requests,1)
            self.a.delete()
            with capture() as third: self.assertEqual(self.search(A),[])
            self.assertNotIn('embedding_cache',third)
            self.assertEqual(self.http.embedding_requests,1)

    def test_performance_mcp_cache_owner_and_epoch_isolation(self):
        from ..performance import capture
        with patch.dict(os.environ,{'RAG_AGENT_EMBED_CACHE':'1','RAG_AGENT_CACHE_EPOCH':str(uuid4())}):
            with capture() as first: self.assertEqual(self.search(A)[0]['document_id'],self.a.pk)
            with capture() as second: self.assertEqual(self.search(B)[0]['document_id'],self.b.pk)
            with capture() as third: self.assertEqual(self.search(B)[0]['document_id'],self.b.pk)
            self.assertEqual([x['embedding_cache'] for x in (first,second,third)],['miss','miss','hit'])
            with patch.dict(os.environ,{'RAG_AGENT_CACHE_EPOCH':str(uuid4())}):
                with capture() as fourth: self.search(A)
            self.assertEqual(fourth['embedding_cache'],'miss')
            self.assertEqual(self.http.embedding_requests,3)

    def test_performance_native_cache_rechecks_changed_corpus(self):
        from ..performance import capture
        from ..advanced.registry import dispatch
        args={'question':'Project Atlas equipment cost per unit'}
        with patch.dict(os.environ,{'RAG_AGENT_TOOL_TRANSPORT':'native','RAG_AGENT_EMBED_CACHE':'1','RAG_AGENT_CACHE_EPOCH':str(uuid4())}):
            with capture() as first: original=dispatch('knowledge_search',args,A)
            extra=self.document(A,'new-doc.txt','Project Atlas additional authorized evidence.')
            with capture() as second: changed=dispatch('knowledge_search',args,A)
            self.assertEqual((first['embedding_cache'],second['embedding_cache']),('miss','hit'))
            self.assertEqual([p['document_id'] for p in original],[self.a.pk])
            self.assertEqual([p['document_id'] for p in changed],[self.a.pk,extra.pk])
            self.assertIn('scope_recheck_ms',second)
            self.assertEqual(self.http.embedding_requests,1)

    def test_performance_cache_does_not_bypass_manual_approval(self):
        KnowledgeChunk.objects.filter(document=self.a).update(text='Project Atlas uses PostgreSQL as its database. Project Atlas uses Keycloak for authentication. Each equipment unit costs 120 SGD.')
        with patch.dict(os.environ,{'RAG_AGENT_EMBED_CACHE':'1','RAG_AGENT_CACHE_EPOCH':str(uuid4())}):
            for i in range(3):
                run=self.structured_run(manual=True)
                self.assertTrue(process_one());run.refresh_from_db()
                self.assertEqual(run.status,'awaiting_approval')
                self.assertEqual(getattr(self.http,'embedding_requests',0),0 if i==0 else 1)
                self.assertFalse(run.events.filter(payload__tool_dispatched=True).exists())
                a=run.approvals.get(status='pending')
                self.structured_decide(run,a,'reject' if i==1 else 'approve')
                if i!=1:
                    self.assertTrue(process_one());run.refresh_from_db()
                    self.assertEqual(run.status,'completed',run.error_code)
                    self.assertTrue(run.events.filter(payload__embedding_cache='miss' if i==0 else 'hit',payload__tool_dispatched=True).exists())
                else:
                    run.refresh_from_db();a.refresh_from_db()
                    self.assertEqual((run.status,run.error_code,a.status),('failed','approval_rejected','rejected'))
                    self.assertFalse(run.events.filter(payload__tool_dispatched=True).exists())
            self.assertEqual(self.http.embedding_requests,1)

    def test_performance_benchmark_read_only_and_redacted(self):
        from django.core.management import call_command
        from io import StringIO
        out=StringIO()
        with patch.dict(os.environ,{'RAG_AGENT_CACHE_EPOCH':str(uuid4())}):
            call_command('agent_perf_benchmark',owner_document_id=self.a.pk,
                         question='Project Atlas equipment cost per unit',repeats=2,
                         transport='native',stdout=out)
        report=json.loads(out.getvalue())
        self.assertEqual(len(report['samples']),5)
        self.assertTrue(report['same_retrieved_passages'])
        self.assertEqual(report['observed_cache_hits'],2)
        self.assertEqual(self.http.embedding_requests,3)
        self.assertEqual(AgentRun.objects.count(),0)
        self.assertNotIn(A,out.getvalue()); self.assertNotIn('120 Singapore dollars',out.getvalue())
        self.assertNotIn('Project Atlas equipment cost per unit',out.getvalue())

    def test_system_all_seven_fixtures_authenticated_end_to_end(self):
        """Run the actual versioned scorer against seven API-created MCP runs."""
        from rest_framework.test import APIClient
        from core.authentication import TokenUser
        from ai_frameworks.observability.agent_evaluation import CASES
        from ai_frameworks.observability.models import Execution
        from chat.models import Conversation
        KnowledgeChunk.objects.filter(document=self.a).update(text=(
            'Project Atlas uses PostgreSQL as its database. The authentication service is Keycloak. '
            'Each equipment unit costs 120 SGD.'))
        api=APIClient();api.force_authenticate(user=signed_in(A, ADMIN))
        foreign=APIClient();foreign.force_authenticate(user=signed_in(B, ADMIN))
        base='/api/chat/agent-runs/'
        evaluation='/api/observability/agent-evaluation/'
        with patch.dict(os.environ,{'RAG_AGENT_EMBED_CACHE':'1','RAG_AGENT_CACHE_EPOCH':str(uuid4())}):
            for case,objective,policy,_ in CASES:
                with self.subTest(case=case):
                    payload=dict(objective=objective,request_id=str(uuid4()),mode='multi',approval_policy=policy)
                    created=api.post(base,payload,format='json')
                    self.assertEqual(created.status_code,202,created.data)
                    run_id=created.data['id'];url=base+run_id+'/'
                    # Refresh and idempotent submission cannot create a second run.
                    self.assertEqual(api.post(base,payload,format='json').data['id'],run_id)
                    self.assertEqual(foreign.get(url).status_code,404)
                    self.assertTrue(process_one())
                    current=api.get(url).data
                    decisions=0
                    while current['status']=='awaiting_approval':
                        decisions+=1;self.assertLessEqual(decisions,4)
                        approval=current['approval'];self.assertEqual(approval['status'],'pending')
                        decision='reject' if case=='manual-reject' or (case=='refinement-reject' and decisions==2) else 'approve'
                        action=url+'approvals/'+approval['id']+'/'
                        self.assertEqual(foreign.post(action,{'decision':decision},format='json').status_code,404)
                        self.assertEqual(api.post(action,{'decision':decision},format='json').status_code,200)
                        if decision=='approve': self.assertTrue(process_one())
                        current=api.get(url).data
                    self.assertEqual(current['status'],'failed' if case in ('manual-reject','refinement-reject') else 'completed',current)
                    self.assertEqual(current['error_code'],'approval_rejected' if case in ('manual-reject','refinement-reject') else '')
                    if case in ('manual-reject','refinement-reject'):
                        self.assertEqual(current['answer'],'');self.assertEqual(current['sources'],[])
                    self.assertTrue(all(s['document_id']==self.a.pk for s in current['sources']))
                    result=api.get(evaluation).data
                    row=next(c for c in result['cases'] if c['case']==case)
                    self.assertEqual(row['run_id'],run_id);self.assertEqual(row['status'],'pass',row['checks'])
        result=api.get(evaluation).data
        self.assertEqual((result['passed'],result['failed'],result['scored']),(7,0,7))
        self.assertEqual(result['pass_rate'],1.0)
        self.assertEqual(foreign.get(evaluation).data['scored'],0)
        self.assertEqual(AgentRun.objects.count(),7)
        self.assertEqual(Execution.objects.filter(owner_sub=A).count(),7)
        self.assertFalse(Conversation.objects.exists())
        self.assertFalse(process_one())

    def test_system_five_framework_rag_api_routes(self):
        self.addCleanup(gc.collect)  # A framework searches in a thread of its own; its database session ends when the thread object is collected.
        """Same owner/corpus through all five APIs; real SQL and graph, synthetic inference."""
        from contextlib import ExitStack
        from psycopg.conninfo import conninfo_to_dict
        from rest_framework.test import APIClient
        from core.authentication import TokenUser
        from ai_frameworks.langgraph_agent.persistence.checkpointer import get_checkpoint_conninfo, setup_checkpoints
        from ai_frameworks.langgraph_agent.persistence.checkpoints import delete_checkpoints
        from ai_frameworks.langgraph_agent.persistence.threads import build_thread_id
        from ai_frameworks.observability.models import Execution
        from chat.models import Conversation
        # Checkpointer DDL must never touch the application database.
        self.assertEqual(conninfo_to_dict(get_checkpoint_conninfo())['dbname'],connection.settings_dict['NAME'])
        setup_checkpoints()
        KnowledgeChunk.objects.filter(document=self.a).update(text='Project Atlas uses PostgreSQL as its database.')
        api=APIClient();api.force_authenticate(user=signed_in(A, ADMIN))
        other=APIClient();other.force_authenticate(user=signed_in(B, ADMIN))
        question='Which database does Project Atlas use?'
        answer='PostgreSQL [1].'
        def generate(*args,**kwargs):
            passages=kwargs['passages'] if 'passages' in kwargs else args[1]
            self.assertEqual([p['document_id'] for p in passages],[self.a.pk])
            self.assertNotIn('999',repr(passages))
            return iter([answer])
        def langflow_generate(text):
            payload=json.loads(text)
            self.assertEqual(set(payload),{'question','source_passages'})
            self.assertEqual(payload['source_passages'],[{'citation':1,'text':'Project Atlas uses PostgreSQL as its database.'}])
            return {'answer':answer}
        with ExitStack() as stack:
            # Only inference is mocked; each real retrieval adapter applies current owner scope.
            for target,vector in [('chat.views.embed',[[1.0,0.0,0.0]]),('knowledge.retrieval.embed',[[1.0,0.0,0.0]]),
                                  ('ai_frameworks.langchain_rag.embed_query',[1.0,0.0,0.0]),('ai_frameworks.llamaindex_rag.embed_query',[1.0,0.0,0.0])]:
                stack.enter_context(patch(target,return_value=vector))
            generators={}
            for engine,target in [('custom','ai_frameworks.engine.custom_stream_generate'),('langchain','ai_frameworks.engine.stream_with_chain'),
                                  ('langgraph','ai_frameworks.langgraph_agent.nodes.stream_with_chain'),('llamaindex','ai_frameworks.engine.stream_with_llamaindex')]:
                generators[engine]=stack.enter_context(patch(target,side_effect=generate))
            stack.enter_context(patch.dict(os.environ,{'LANGFLOW_ENABLED':'true','LANGFLOW_RAG_API_ENABLED':'true'}))
            stack.enter_context(patch('ai_frameworks.langflow.rag.get_langflow_config'))
            flow=stack.enter_context(patch('ai_frameworks.langflow.rag.run_langflow_rag',side_effect=langflow_generate))
            for engine in ('custom','langchain','langgraph','llamaindex'):
                with self.subTest(engine=engine):
                    result=api.post('/api/chat/ask-stream/',{'question':question,'engine':engine,'mode':'rag','provider':'ollama'},format='json',HTTP_ACCEPT='text/event-stream')
                    self.assertEqual(result.status_code,200);self.assertTrue(result.streaming)
                    try: frames=b''.join(result.streaming_content).decode('utf-8')
                    finally: result.close()
                    self.assertIn('event: done',frames,frames);self.assertNotIn('event: error',frames)
                    done=next(json.loads(f.splitlines()[1][6:]) for f in frames.split('\n\n') if f.startswith('event: done\n'))
                    self.assertEqual(done['assistant_message']['content'],answer)
                    self.assertEqual([p['document_id'] for p in done['assistant_message']['sources']],[self.a.pk])
                    cid=done['conversation']['id'];self.assertEqual(other.get(f'/api/chat/conversations/{cid}/').status_code,404)
                    if engine=='langgraph':
                        self.addCleanup(delete_checkpoints,build_thread_id(A,cid))
                        checkpoint=api.get(f'/api/chat/conversations/{cid}/checkpoints/')
                        self.assertEqual(checkpoint.status_code,200)
                        self.assertGreater(checkpoint.data['checkpoint_count'],0)
                        self.assertNotIn(question,repr(checkpoint.data));self.assertNotIn(answer,repr(checkpoint.data))
                    generators[engine].assert_called_once()
            result=api.post('/api/langflow/rag/',{'question':question},format='json')
            self.assertEqual(result.status_code,200,result.data);self.assertEqual(result.data['answer'],answer)
            self.assertEqual([p['document_id'] for p in result.data['sources']],[self.a.pk]);flow.assert_called_once()
        # Langflow remains temporary; four streaming routes save conversations.
        self.assertEqual(Conversation.objects.filter(owner_sub=A).count(),4)
        self.assertEqual(AgentRun.objects.count(),0)
        rows=list(Execution.objects.filter(owner_sub=A).values_list('metadata',flat=True))
        self.assertEqual(len(rows),5);self.assertEqual({m['engine'] for m in rows},{'custom','langchain','langgraph','llamaindex','langflow'})
        self.assertTrue(all(m['status']=='success' for m in rows));self.assertNotIn(question,repr(rows));self.assertNotIn(answer,repr(rows))

    def test_system_manual_pause_refresh_cancel_and_no_replay(self):
        """New API client after pause observes the same approval; cancellation closes it."""
        from rest_framework.test import APIClient
        from core.authentication import TokenUser
        from ai_frameworks.observability.agent_views import snapshot
        api=APIClient();api.force_authenticate(user=signed_in(A))
        payload={'objective':'Calculate 63 * 12.','request_id':str(uuid4()),'mode':'multi','approval_policy':'manual'}
        created=api.post('/api/chat/agent-runs/',payload,format='json')
        self.assertEqual(created.status_code,202)
        run_id=created.data['id'];url='/api/chat/agent-runs/'+run_id+'/'
        self.assertTrue(process_one())
        refreshed=APIClient();refreshed.force_authenticate(user=signed_in(A))
        pending=refreshed.get(url).data;self.assertEqual(pending['status'],'awaiting_approval')
        approval=pending['approval'];self.assertEqual(approval['arguments'],{'expression':'63 * 12'})
        self.assertFalse(process_one())
        cancelled=refreshed.post(url+'cancel/',{},format='json')
        self.assertEqual(cancelled.status_code,200);self.assertEqual(cancelled.data['status'],'cancelled')
        replay=refreshed.post(url+'approvals/'+approval['id']+'/',{'decision':'approve'},format='json')
        self.assertNotEqual(replay.status_code,200);self.assertFalse(process_one())
        row=snapshot(A)[0][1];self.assertEqual(row['status'],'cancelled');self.assertEqual(row['tools'],[])
        self.assertEqual(row['approvals'][0]['status'],'cancelled');self.assertFalse(row['approvals'][0]['consumed'])
