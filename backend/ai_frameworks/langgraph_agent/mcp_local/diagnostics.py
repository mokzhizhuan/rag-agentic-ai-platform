"""Safe local smoke diagnostic: no document content or configuration secrets."""
import json
import sys
import time

from ..advanced.registry import configured_transport, dispatch
from .client import discover, call_tool
from .protocol import VERSION, MCPError


def main():
    started = time.monotonic()
    try:
        transport = configured_transport()
        names = [t['name'] for t in discover()]
        result = call_tool('calculator', {'expression': '120 * 25'}, 'mcp-diagnostics')
        diagnostic = {}
        configured = dispatch('calculator', {'expression': '120 * 25'}, 'mcp-diagnostics', diagnostics=diagnostic)
        if result != '3000' or configured != result:
            raise MCPError('mcp_invalid_output')
        print(json.dumps({'status': 'ok', 'protocol_version': VERSION, 'configured_transport': transport,
                          'discovered_tools': names, 'calculator_result': result,
                          'configured_dispatch': diagnostic.get('tool_transport', 'native'),
                          'elapsed_ms': round((time.monotonic()-started)*1000)}, indent=2))
        return 0
    except MCPError as exc:
        print(json.dumps({'status': 'error', 'error_code': exc.code}), file=sys.stderr)
        return 1
    except Exception:
        print(json.dumps({'status': 'error', 'error_code': 'mcp_unavailable'}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
