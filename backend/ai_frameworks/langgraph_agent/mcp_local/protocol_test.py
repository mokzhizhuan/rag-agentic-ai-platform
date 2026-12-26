"""Pure Python tests, including real MCP subprocess round-trips."""
import io
import json
import os
import sys
import time
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from ..advanced.controller import Controller
from ..advanced.registry import InvalidDecision, dispatch
from ..multi.engine import Team, initial
from . import client, server
from .protocol import (VERSION, MAX_FRAME, MCPError, decode, encode,
                       tool_list, tool_result, unpack_result, public_diagnostics)

USER = SimpleNamespace(is_authenticated=True, sub='mcp-owner-a', roles=['rag-user'])
PASSAGE = dict(document_id=9, chunk_index=0, page=None, similarity=0.8,
               filename='test.txt', text='Project Atlas. Each equipment unit costs 120 Singapore dollars.')


def request(rid, method, params=None):
    obj = {'jsonrpc': '2.0', 'id': rid, 'method': method}
    if params is not None:
        obj['params'] = params
    return obj


def handshake():
    return [request(1, 'initialize', {'protocolVersion': VERSION, 'capabilities': {}, 'clientInfo': {'name': 'test', 'version': '1'}}),
            {'jsonrpc': '2.0', 'method': 'notifications/initialized'}]


class ProtocolTests(TestCase):
    def error(self, code, operation):
        with self.assertRaises(MCPError) as result:
            operation()
        self.assertEqual(result.exception.code, code)

    def frames(self, requests, executor=lambda *_: '4', owner='owner-a'):
        sink = io.BytesIO()
        server.serve(io.BytesIO(b''.join(encode(r) for r in requests)), sink, owner, executor)
        return [decode(line) for line in sink.getvalue().splitlines()]

    def test_real_discovery(self):
        self.assertEqual(client.discover(), tool_list())
        self.assertEqual([t['name'] for t in tool_list()], ['calculator', 'knowledge_search'])
        self.assertNotIn('owner', str([t['inputSchema'] for t in tool_list()]))

    def test_real_calculator(self):
        self.assertEqual(client.call_tool('calculator', {'expression': '120 * 25'}, 'owner-a'), '3000')
        self.assertEqual(client.call_tool('calculator', {'expression': '25 / 2'}, 'owner-b'), '12.5')

    def test_real_calculator_rejects_invalid(self):
        for expression in ('10/0', '2**8', '__import__("os")'):
            self.error('mcp_tool_error', lambda: client.call_tool('calculator', {'expression': expression}, 'owner-a'))

    def test_owner_injection_rejected_before_spawn(self):
        with patch.object(client, 'PipeSession') as proc:
            with self.assertRaises(InvalidDecision):
                client.call_tool('knowledge_search', {'question': 'test', 'owner_sub': 'owner-b'}, 'owner-a')
            with self.assertRaises(InvalidDecision):
                client.call_tool('shell', {}, 'owner-a')
            proc.assert_not_called()

    def test_private_owner_bound_in_server(self):
        seen = []
        replies = self.frames(handshake()+[request(2, 'tools/list'), request(3, 'tools/call', {'name': 'knowledge_search', 'arguments': {'question': 'test'}})],
                               lambda n, a, o: seen.append((n, a, o)) or [PASSAGE])
        self.assertEqual(seen, [('knowledge_search', {'question': 'test'}, 'owner-a')])
        self.assertEqual(unpack_result('knowledge_search', replies[-1]['result']), [PASSAGE])

    def test_server_rejects_injection_and_unknown_tool(self):
        calls = []
        def denied(*args):
            calls.append(args)
            return '4'
        r = self.frames(handshake()+[request(2, 'tools/call', {'name': 'knowledge_search', 'arguments': {'question': 'x', 'owner': 'owner-b'}}),
                                      request(3, 'tools/call', {'name': 'shell', 'arguments': {}}),
                                      request(4, 'tools/call', {'name': 'calculator', 'arguments': {'expression': '2+2'}, 'owner': 'owner-b'})], denied)
        self.assertTrue(r[1]['result']['isError'])
        self.assertEqual(r[2]['error']['code'], -32602)
        self.assertEqual(r[3]['error']['code'], -32602)
        self.assertEqual(calls, [])

    def test_requires_initialized_notification(self):
        r = self.frames([request(8, 'tools/list'), handshake()[0], request(9, 'tools/list')])
        self.assertEqual(r[0]['error']['code'], -32600)
        self.assertEqual(r[2]['error']['code'], -32600)

    def test_server_unknown_method(self):
        r = self.frames(handshake()+[request(2, 'resources/read', {'uri': 'file:///etc/passwd'})])
        self.assertEqual(r[-1]['error']['code'], -32601)

    def test_server_error_does_not_expose_private_exception(self):
        def fail(*_):
            raise ValueError('secret-owner-value')
        result = self.frames(handshake()+[request(2, 'tools/call', {'name': 'calculator', 'arguments': {'expression': '2+2'}})], fail)[-1]['result']
        self.assertTrue(result['isError'])
        self.assertNotIn('secret-owner-value', str(result))

    def test_invalid_owner(self):
        for owner in ('', ' owner', 'x'*121, None, 'a\x00b'):
            self.error('mcp_config_error', lambda: client.child_env(owner))

    def test_environment_is_minimal(self):
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'secret', 'LANGSMITH_API_KEY': 'secret', 'POSTGRES_PASSWORD': 'secret', 'RAG_MCP_OWNER': 'wrong', 'RAG_AGENT_TOOL_TRANSPORT': 'mcp'}):
            env = client.child_env('correct')
        self.assertEqual(env['RAG_MCP_OWNER'], 'correct')
        self.assertEqual(env['RAG_AGENT_TOOL_TRANSPORT'], 'native')
        self.assertEqual(env['RAG_MCP_PARENT_PID'], str(os.getpid()))
        for key in ('OPENAI_API_KEY', 'LANGSMITH_API_KEY', 'POSTGRES_PASSWORD'):
            self.assertNotIn(key, env)

    def test_duplicate_and_invalid_json(self):
        for raw in (b'{"a":1,"a":2}', b'{"a":NaN}', b'[]', b'\xff', b'x'*(MAX_FRAME+1)):
            self.error('mcp_protocol_error', lambda: decode(raw))

    def test_structured_output_validated(self):
        self.assertEqual(unpack_result('knowledge_search', tool_result('knowledge_search', [PASSAGE])), [PASSAGE])
        valid = tool_result('calculator', '4')
        bad = deepcopy(valid); bad['structuredContent']['result'] = '5'
        self.error('mcp_invalid_output', lambda: unpack_result('calculator', bad))
        self.error('mcp_invalid_output', lambda: tool_result('calculator', 'not a number'))
        self.error('mcp_invalid_output', lambda: tool_result('knowledge_search', [dict(PASSAGE, owner_sub='owner-b')]))
        self.error('mcp_invalid_output', lambda: tool_result('knowledge_search', [PASSAGE]*3))

    def test_wrong_response_id(self):
        script = 'import sys; sys.stdin.readline(); print(\'{"jsonrpc":"2.0","id":999,"result":{}}\',flush=True)'
        with client.PipeSession((sys.executable, '-u', '-c', script), client.child_env('owner-a'), 3, lambda: False) as session:
            self.error('mcp_protocol_error', lambda: session.request(1, 'ping', {}))
        self.assertIsNotNone(session.proc.poll())

    def test_discovery_schema_drift_rejected(self):
        class Fake:
            def request(self, rid, method, params):
                if rid == 1:
                    return {'protocolVersion': VERSION, 'serverInfo': server.SERVER_INFO, 'capabilities': {'tools': {'listChanged': False}}}
                return {'tools': tool_list()+[{'name': 'shell'}]}
            def send(self, _):
                pass
        self.error('mcp_discovery_error', lambda: client.PipeSession.discover(Fake()))

    def test_timeout_reaps_child(self):
        cmd = (sys.executable, '-u', '-c', 'import time; time.sleep(60)')
        with client.PipeSession(cmd, client.child_env('owner-a'), 0.2, lambda: False) as session:
            self.error('mcp_timeout', session.receive)
        self.assertIsNotNone(session.proc.poll())

    def test_cancellation_reaps_child(self):
        started = time.monotonic()
        cmd = (sys.executable, '-u', '-c', 'import time; time.sleep(60)')
        with client.PipeSession(cmd, client.child_env('owner-a'), 5, lambda: time.monotonic()-started>0.25) as session:
            self.error('mcp_cancelled', session.receive)
        self.assertIsNotNone(session.proc.poll())

    def test_oversize_response_rejected(self):
        cmd = (sys.executable, '-u', '-c', f"print('x'*{MAX_FRAME+1},flush=True)")
        with client.PipeSession(cmd, client.child_env('owner-a'), 3, lambda: False) as session:
            self.error('mcp_protocol_error', session.receive)
        self.assertIsNotNone(session.proc.poll())

    def test_stale_parent_rejected(self):
        env = client.child_env('owner-a'); env['RAG_MCP_PARENT_PID'] = '0'
        with client.PipeSession(client.COMMAND, env, 3, lambda: False) as session:
            self.error('mcp_unavailable', session.receive)
        self.assertNotEqual(session.proc.returncode, 0)

    def test_docker_pid_one_valid_parent(self):
        with patch.dict(os.environ, {'RAG_MCP_PARENT_PID': '1'}), patch.object(server.os, 'getppid', return_value=1), patch.object(server.ctypes, 'CDLL') as libc:
            libc.return_value.prctl.return_value = 0
            server.bind_parent()
            libc.return_value.prctl.assert_called_once()

    def test_public_progress_only_safe_metadata(self):
        from ..advanced.api_adapter import progress_payload
        event = dict(node='advanced_tool', iteration_count=1, tool_call_count=1, model_call_count=1,
                     tool='calculator', tool_status='success', tool_transport='mcp',
                     tool_error_code='mcp_timeout', owner='private')
        success = progress_payload(event)
        self.assertEqual(success['tool_transport'], 'mcp')
        self.assertNotIn('tool_error_code', success)
        self.assertNotIn('owner', success)
        error = progress_payload({**event, 'tool_status': 'error'})
        self.assertEqual(error['tool_error_code'], 'mcp_timeout')
        self.assertNotIn('tool_error_code', progress_payload({**event, 'tool_status': 'error', 'tool_error_code': 'private'}))

    def test_registry_transport_and_no_fallback(self):
        diagnostics = {}
        with patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT': 'native'}):
            self.assertEqual(dispatch('calculator', {'expression': '3+4'}, 'owner-a', diagnostics=diagnostics), '7')
        self.assertEqual(diagnostics, {})
        with patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT': 'mcp'}):
            self.assertEqual(dispatch('calculator', {'expression': '3+4'}, 'owner-a', diagnostics=diagnostics), '7')
            self.assertEqual(diagnostics, {'tool_transport': 'mcp'})
            with patch.object(client, 'call_tool', side_effect=MCPError('mcp_timeout')), patch('ai_frameworks.langgraph_agent.advanced.registry.dispatch_native') as native:
                self.error('mcp_timeout', lambda: dispatch('calculator', {'expression': '3+4'}, 'owner-a', diagnostics=diagnostics))
                native.assert_not_called()
            self.assertEqual(diagnostics, {'tool_transport': 'mcp', 'tool_error_code': 'mcp_timeout'})
        with patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT': 'remote'}):
            self.error('mcp_config_error', lambda: dispatch('calculator', {'expression': '3+4'}, 'owner-a'))

    def test_diagnostics_allowlist(self):
        self.assertEqual(public_diagnostics({'tool_transport': 'mcp', 'tool_error_code': 'mcp_timeout', 'owner': 'secret'}), {'tool_transport': 'mcp', 'tool_error_code': 'mcp_timeout'})
        self.assertEqual(public_diagnostics({'tool_transport': 'mcp', 'tool_error_code': 'secret'}), {'tool_transport': 'mcp'})
        self.assertEqual(public_diagnostics({'tool_transport': 'remote'}), {})

    def test_advanced_default_dispatch_real_mcp(self):
        plan = iter(['{"action":"tool","name":"calculator","arguments":{"expression":"25*12"}}', '{"action":"final"}'])
        c = Controller(USER, model=lambda s, purpose: next(plan) if purpose=='planning' else '300')
        s = c.initial('Calculate 25*12')
        with patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT': 'mcp'}):
            c.initialize(s); self.assertEqual(c.plan(s), 'tool'); c.execute(s)
            self.assertEqual(c.tool_diagnostics, {'tool_transport': 'mcp'})
            self.assertEqual(s['tool_history'][0]['output'], '300')
            self.assertEqual(c.observe(s), 'plan'); self.assertEqual(c.plan(s), 'final'); c.final(s)
        self.assertEqual(s['status'], 'completed')

    def test_multi_default_dispatch_real_mcp(self):
        rid = uuid4(); objective = 'Calculate 15 * 4 first, then subtract 10 from the result.'
        team = Team(USER, rid, objective, model=lambda *_: self.fail('Unexpected LLM call.'))
        state = initial(USER, objective, rid); node = 'supervisor'; transport = []
        with patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT': 'mcp'}):
            for _ in range(16):
                if node == 'end': break
                node = team.step(state, node)
                if team.tool_diagnostics: transport.append(dict(team.tool_diagnostics))
        self.assertEqual((state['status'], state['model_calls'], state['tool_calls']), ('completed', 0, 2))
        self.assertEqual(transport, [{'tool_transport': 'mcp'}]*2)
        self.assertIn('50.', state['answer'])

    def test_multi_cancellation_not_tool_failure(self):
        rid=uuid4(); objective='Calculate 2+2'; t=Team(USER,rid,objective); s=initial(USER,objective,rid)
        with patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT':'mcp'}), patch.object(client,'call_tool',side_effect=MCPError('mcp_cancelled')):
            node=t.step(s,'supervisor'); self.assertEqual(t.step(s,node),'end')
        self.assertEqual((s['status'],s['error'],s['tool_calls']),('cancelled','',1))
        self.assertEqual(t.tool_diagnostics['tool_error_code'],'mcp_cancelled')

    def test_advanced_cancellation_not_tool_failure(self):
        c=Controller(USER, model=lambda *_:'{"action":"tool","name":"calculator","arguments":{"expression":"2+2"}}')
        s=c.initial('Calculate 2+2'); c.initialize(s); c.plan(s)
        with patch.dict(os.environ, {'RAG_AGENT_TOOL_TRANSPORT':'mcp'}), patch.object(client,'call_tool',side_effect=MCPError('mcp_cancelled')):
            c.execute(s); c.observe(s)
        self.assertEqual(s['status'],'cancelled')
        self.assertEqual(s['tool_call_count'],1)
        self.assertEqual(c.tool_diagnostics['tool_error_code'],'mcp_cancelled')
