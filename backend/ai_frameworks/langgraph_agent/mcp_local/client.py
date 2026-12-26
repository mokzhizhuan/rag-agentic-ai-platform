"""One short-lived MCP session per tool call, bounded and cancellable on Linux.

No arbitrary executables, URLs, shell commands or remote MCP servers are accepted.
"""
import os
import select
import signal
import subprocess
import sys
import time
from pathlib import Path

from ..advanced.registry import validate_arguments, normalize_output
from .protocol import VERSION, SERVER_INFO, MAX_FRAME, MCPError, decode, encode, owner_identity, tool_list, unpack_result

ROOT = Path(__file__).resolve().parents[3]
COMMAND = (sys.executable, '-u', '-B', '-m', 'ai_frameworks.langgraph_agent.mcp_local.server')


def child_env(owner, *, knowledge=False):
    env = {key: os.environ[key] for key in ('PATH', 'HOME', 'LANG', 'LC_ALL', 'LC_CTYPE', 'TZ') if key in os.environ}
    env.update(RAG_MCP_OWNER=owner_identity(owner), RAG_MCP_PARENT_PID=str(os.getpid()), RAG_AGENT_TOOL_TRANSPORT='native',
               PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1',
               LANGSMITH_TRACING='false', LANGCHAIN_TRACING_V2='false', LANGCHAIN_TRACING='false')
    if knowledge:
        # Use the live Django connection configuration (including test DB name),
        # not a stale production POSTGRES_DB environment variable.
        from django.db import connections
        db = connections['default'].settings_dict
        options = db.get('OPTIONS') or {}
        from config.database_pool import reset_session
        pool = options.get('pool')
        known_pool = (set(options) == {'pool'} and isinstance(pool, dict)
                      and pool.get('reset') is reset_session)
        if db['ENGINE'] != 'django.db.backends.postgresql' or (options and not known_pool):
            raise MCPError('mcp_config_error')
        for key in ('NAME', 'USER', 'PASSWORD', 'HOST', 'PORT'):
            value = db.get(key)
            if value is None or (key == 'NAME' and not value):
                raise MCPError('mcp_config_error')
            env['RAG_MCP_DB_' + key] = str(value)
        for key in ('EMBEDDING_PROVIDER', 'OLLAMA_EMBED_MODEL', 'OLLAMA_BASE_URL', 'RAG_TOP_K', 'RAG_MIN_SIMILARITY',
                    'RAG_AI_RESOURCES', 'RAG_AI_WAIT_SECONDS', 'RAG_AI_QUEUE_SECONDS', 'RAG_AI_CONNECT_SECONDS',
                    'RAG_AI_READ_SECONDS', 'RAG_AI_CONNECT_RETRIES', 'RAG_AI_BREAKER_FAILURES',
                    'RAG_AI_BREAKER_SECONDS', 'RAG_AI_KEEP_ALIVE_SECONDS'):
            if key in os.environ:
                env[key] = os.environ[key]
    return env


class PipeSession:
    """Private transport. Production call sites use the fixed command above."""
    def __init__(self, command, env, timeout, cancelled):
        self.command, self.env, self.timeout, self.cancelled = command, env, timeout, cancelled
        self.proc = None
        self.buffer = bytearray()

    def check(self):
        flag = self.cancelled()
        if type(flag) is not bool:
            raise MCPError('mcp_config_error')
        if flag:
            raise MCPError('mcp_cancelled')
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise MCPError('mcp_timeout')
        return remaining

    def __enter__(self):
        if sys.platform != 'linux':
            raise MCPError('mcp_config_error')
        self.deadline = time.monotonic() + self.timeout
        self.check()
        from ..performance import measured
        try:
            with measured('mcp_spawn_ms'):
                self.proc = subprocess.Popen(self.command, cwd=ROOT, env=self.env, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                                         start_new_session=True, shell=False)
            os.set_blocking(self.proc.stdin.fileno(), False)
            os.set_blocking(self.proc.stdout.fileno(), False)
        except OSError:
            self.close()
            raise MCPError('mcp_unavailable') from None
        return self

    def close(self):
        if self.proc is None:
            return
        proc = self.proc
        try:
            if proc.stdin is not None:
                proc.stdin.close()
            try:
                proc.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait(timeout=2)
        finally:
            if proc.stdout is not None:
                proc.stdout.close()

    def __exit__(self, *_):
        self.close()

    def send(self, obj):
        data = memoryview(encode(obj))
        fd = self.proc.stdin.fileno()
        while data:
            _, writable, _ = select.select([], [fd], [], min(self.check(), 0.2))
            if writable:
                try:
                    data = data[os.write(fd, data):]
                except BlockingIOError:
                    continue
                except OSError:
                    raise MCPError('mcp_unavailable') from None

    def receive(self):
        fd = self.proc.stdout.fileno()
        while True:
            self.check()
            idx = self.buffer.find(b'\n')
            if idx >= 0:
                if idx > MAX_FRAME:
                    raise MCPError('mcp_protocol_error')
                data = bytes(self.buffer[:idx])
                del self.buffer[:idx+1]
                return decode(data)
            if len(self.buffer) > MAX_FRAME:
                raise MCPError('mcp_protocol_error')
            readable, _, _ = select.select([fd], [], [], min(self.check(), 0.2))
            if readable:
                try:
                    chunk = os.read(fd, 4096)
                except BlockingIOError:
                    continue
                except OSError:
                    raise MCPError('mcp_unavailable') from None
                if not chunk:
                    raise MCPError('mcp_unavailable')
                self.buffer.extend(chunk)

    def request(self, rid, method, params):
        self.send({'jsonrpc': '2.0', 'id': rid, 'method': method, 'params': params})
        msg = self.receive()
        if msg.get('jsonrpc') != '2.0' or type(msg.get('id')) is not int or msg['id'] != rid:
            raise MCPError('mcp_protocol_error')
        if set(msg) != {'jsonrpc', 'id', 'result'}:
            raise MCPError('mcp_protocol_error')
        return msg['result']

    def discover(self):
        result = self.request(1, 'initialize', {'protocolVersion': VERSION, 'capabilities': {}, 'clientInfo': {'name': 'rag-agent-client', 'version': '1.0.0'}})
        if (type(result) is not dict or result.get('protocolVersion') != VERSION or result.get('serverInfo') != SERVER_INFO
                or result.get('capabilities') != {'tools': {'listChanged': False}}):
            raise MCPError('mcp_discovery_error')
        self.send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        listing = self.request(2, 'tools/list', {})
        if listing != {'tools': tool_list()}:
            raise MCPError('mcp_discovery_error')
        return listing['tools']


def discover():
    with PipeSession(COMMAND, child_env('mcp-diagnostics'), 10, lambda: False) as session:
        return session.discover()


def verify_scope(passages, owner):
    """Check returned source identity and text against the same authorized DB.

    Defense in depth: never trust an arbitrary returned document ID or text.
    """
    owner_identity(owner)
    if type(passages) is not list or len(passages)>8:
        raise MCPError('mcp_scope_error')
    for p in passages:
        try:
            if normalize_output('knowledge_search',[p]) != [p]:
                raise ValueError()
        except (ValueError, TypeError):
            raise MCPError('mcp_scope_error') from None
    if not passages:
        return
    from knowledge.embeddings import config
    from knowledge.models import KnowledgeChunk
    provider, model = config()
    if provider != 'ollama':
        raise MCPError('mcp_scope_error')
    keys = {(p['document_id'], p['chunk_index']) for p in passages}
    if len(keys) != len(passages):
        raise MCPError('mcp_scope_error')
    rows = KnowledgeChunk.objects.filter(document__owner_sub=owner, document__status='ready',
                                        document__embedding_provider=provider, document__embedding_model=model,
                                        document_id__in={k[0] for k in keys}, index__in={k[1] for k in keys})
    actual = {(r['document_id'], r['index']): (r['document__filename'][:150], r['page'], r['text'][:800])
              for r in rows.values('document_id', 'index', 'document__filename', 'page', 'text')}
    for p in passages:
        if actual.get((p['document_id'], p['chunk_index'])) != (p['filename'], p['page'], p['text']):
            raise MCPError('mcp_scope_error')


def call_tool(name, arguments, owner, *, cancelled=None):
    args = validate_arguments(name, arguments)
    flag = cancelled if cancelled is not None else lambda: False
    from ..performance import (private_root, cache_enabled, recording, child_profile_file,
                               collect_child_profile, measured)
    profile = None
    try:
        env = child_env(owner, knowledge=name == 'knowledge_search')
        if name == 'knowledge_search' and (cache_enabled() or recording()):
            root = private_root()
            if root is not None:
                env['RAG_MCP_PERF_DIR'] = str(root)
                env['RAG_AGENT_EMBED_CACHE'] = '1' if cache_enabled() else '0'
                env['RAG_AGENT_CACHE_BACKEND'] = 'redis' if os.getenv('RAG_AGENT_CACHE_BACKEND') == 'redis' else 'sqlite'
                env['RAG_AGENT_CACHE_EPOCH'] = os.getenv('RAG_AGENT_CACHE_EPOCH', '1')
                if recording():
                    profile = child_profile_file(root)
                    if profile is not None:
                        env['RAG_MCP_PERF_PROFILE'] = str(profile)
        with PipeSession(COMMAND, env, 120 if name == 'knowledge_search' else 10, flag) as session:
            with measured('mcp_discovery_ms'):
                session.discover()
            with measured('mcp_rpc_ms'):
                result = session.request(3, 'tools/call', {'name': name, 'arguments': args})
            output = unpack_result(name, result)
            session.check()
            if name == 'knowledge_search':
                with measured('scope_recheck_ms'):
                    verify_scope(output, owner)
            session.check()
            return output
    except MCPError:
        raise
    except Exception:
        raise MCPError('mcp_unavailable') from None
    finally:
        collect_child_profile(profile)
