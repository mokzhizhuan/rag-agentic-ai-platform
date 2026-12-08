"""Local trusted stdio MCP server. No TCP listener or model-selected commands."""
import ctypes
import os
import signal
import sys
from contextlib import redirect_stdout

from ..advanced.registry import TOOLS, dispatch_native, normalize_output, validate_arguments
from .protocol import VERSION, SERVER_INFO, MAX_FRAME, MCPError, decode, encode, owner_identity, tool_list, tool_result


def execute(name, args, owner):
    # Calculator remains lightweight. The knowledge tool uses the same registry
    # and authorized retrieval path as native execution, in read-only Django.
    from ..performance import capture, measured, write_child_profile
    with capture() as profile:
        try:
            return _execute(name, args, owner, measured)
        finally:
            if name == 'knowledge_search':
                write_child_profile(profile)


def _execute(name, args, owner, measured):
    if name == 'knowledge_search':
        os.environ['DJANGO_SETTINGS_MODULE'] = 'ai_frameworks.langgraph_agent.mcp_local.django_settings'
        with measured('django_setup_ms'):
            import django
            django.setup()
    return normalize_output(name, dispatch_native(name, args, owner))


def serve(reader, writer, owner, executor=execute):
    owner = owner_identity(owner)
    phase = 'new'
    tool_called = False

    def response(rid, *, result=None, error=None):
        obj = {'jsonrpc': '2.0', 'id': rid}
        obj['error' if error is not None else 'result'] = error if error is not None else result
        writer.write(encode(obj))
        writer.flush()

    def reject(rid, code, message):
        response(rid, error={'code': code, 'message': message})

    # A local client uses just 3 requests and one notification per operation.
    # Bound unexpected traffic as well as the size of each incoming frame.
    for _ in range(16):
        line = reader.readline(MAX_FRAME + 2)
        if not line:
            return
        if not line.endswith(b'\n') or len(line) > MAX_FRAME + 1:
            reject(None, -32700, 'Invalid frame.')
            return
        try:
            msg = decode(line[:-1])
        except MCPError:
            reject(None, -32700, 'Invalid JSON.')
            continue
        rid, method = msg.get('id'), msg.get('method')
        has_id = 'id' in msg
        valid_id = type(rid) is int or (isinstance(rid, str) and 0 < len(rid) <= 128)
        if (msg.get('jsonrpc') != '2.0' or not isinstance(method, str)
                or set(msg) - {'jsonrpc', 'id', 'method', 'params'} or (has_id and not valid_id)):
            reject(None, -32600, 'Invalid request.')
            continue
        params = msg.get('params', {})
        if not has_id:
            if method == 'notifications/initialized' and phase == 'initializing' and params == {}:
                phase = 'ready'
            continue  # no responses to notifications
        if type(params) is not dict:
            reject(rid, -32602, 'Invalid parameters.')
            continue
        if method == 'initialize':
            if phase != 'new' or set(params)!={'protocolVersion','capabilities','clientInfo'} or params.get('protocolVersion')!=VERSION or type(params.get('capabilities')) is not dict or type(params.get('clientInfo')) is not dict:
                reject(rid, -32602, 'Invalid initialization.')
                continue
            response(rid, result={'protocolVersion': VERSION, 'capabilities': {'tools': {'listChanged': False}}, 'serverInfo': SERVER_INFO})
            phase = 'initializing'
            continue
        if method == 'ping':
            response(rid, result={})
            continue
        if phase != 'ready':
            reject(rid, -32600, 'Initialization required.')
            continue
        if method == 'tools/list':
            if set(params) - {'_meta', 'cursor'} or params.get('cursor') is not None:
                reject(rid, -32602, 'Pagination not supported.')
                continue
            response(rid, result={'tools': tool_list()})
        elif method == 'tools/call':
            name = params.get('name')
            if not isinstance(name, str) or name not in TOOLS or set(params) != {'name', 'arguments'}:
                reject(rid, -32602, 'Unknown tool or invalid parameters.')
                continue
            if tool_called:
                reject(rid, -32600, 'Tool already executed in this session.')
                continue
            try:
                args = validate_arguments(name, params.get('arguments'))
                # A validated operation consumes the session even if it fails.
                tool_called = True
                # Dependency logging and print statements must not corrupt stdio.
                with redirect_stdout(sys.stderr):
                    output = executor(name, args, owner)
                result = tool_result(name, output)
            except Exception:
                result = {'content': [{'type': 'text', 'text': 'Tool execution failed.'}], 'isError': True}
            response(rid, result=result)
        else:
            reject(rid, -32601, 'Method not supported.')


def bind_parent():
    # Linux parent-death signal closes the remaining crash window when the
    # durable worker is killed while a read-only tool is in flight.
    try:
        expected = int(os.environ['RAG_MCP_PARENT_PID'])
        if sys.platform != 'linux' or expected <= 0 or os.getppid() != expected:
            raise ValueError()
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0 or os.getppid() != expected:
            raise ValueError()
    except (KeyError, ValueError, OSError, AttributeError):
        raise MCPError('mcp_config_error') from None


def main():
    # Bind the owner once from the parent process, never from JSON-RPC params.
    try:
        bind_parent()
        serve(sys.stdin.buffer, sys.stdout.buffer, os.environ.get('RAG_MCP_OWNER'))
    except (MCPError, OSError):
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
