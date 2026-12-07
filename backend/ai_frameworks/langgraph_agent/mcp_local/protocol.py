"""Restricted legacy MCP (2025-11-25) stdio contract for this application."""
import json
import re
from decimal import Decimal, InvalidOperation

from ..advanced.registry import TOOLS, normalize_output

VERSION = '2025-11-25'
SERVER_INFO = {'name': 'rag-local-tools', 'version': '1.0.0'}
MAX_FRAME = 65536
ERRORS = frozenset({'mcp_timeout', 'mcp_cancelled', 'mcp_protocol_error',
                    'mcp_tool_error', 'mcp_unavailable', 'mcp_discovery_error',
                    'mcp_invalid_output', 'mcp_config_error', 'mcp_scope_error'})


class MCPError(ValueError):
    def __init__(self, code):
        self.code = code if code in ERRORS else 'mcp_protocol_error'
        super().__init__(self.code)


def owner_identity(owner):
    if not isinstance(owner, str) or not owner.strip() or owner != owner.strip() or len(owner) > 120 or '\x00' in owner:
        raise MCPError('mcp_config_error')
    return owner


def public_diagnostics(value):
    if type(value) is not dict or value.get('tool_transport') != 'mcp':
        return {}
    result = {'tool_transport': 'mcp'}
    code = value.get('tool_error_code')
    if isinstance(code, str) and code in ERRORS:
        result['tool_error_code'] = code
    return result


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate JSON key.')
        value[key] = item
    return value


def _constant(_):
    raise ValueError('Nonfinite JSON constant.')


def decode(data):
    if not isinstance(data, bytes) or len(data) > MAX_FRAME:
        raise MCPError('mcp_protocol_error')
    try:
        obj = json.loads(data.decode('utf-8'), object_pairs_hook=_unique, parse_constant=_constant)
    except (ValueError, UnicodeError, RecursionError):
        raise MCPError('mcp_protocol_error') from None
    if type(obj) is not dict:
        raise MCPError('mcp_protocol_error')
    return obj


def encode(obj):
    try:
        data = json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode('utf-8')
    except (ValueError, TypeError, RecursionError):
        raise MCPError('mcp_protocol_error') from None
    if len(data) > MAX_FRAME:
        raise MCPError('mcp_protocol_error')
    return data + b'\n'


def tool_list():
    """Fresh schemas derived from the closed registry; no external registration."""
    passage = {'type': 'object', 'additionalProperties': False,
               'properties': {'document_id': {'type': 'integer', 'minimum': 1},
                              'chunk_index': {'type': 'integer', 'minimum': 0},
                              'page': {'type': ['integer', 'null'], 'minimum': 0},
                              'similarity': {'type': 'number', 'minimum': -1, 'maximum': 1},
                              'filename': {'type': 'string', 'maxLength': 150},
                              'text': {'type': 'string', 'maxLength': 800}},
               'required': ['document_id', 'chunk_index', 'page', 'similarity', 'filename', 'text']}
    result = []
    for name, spec in TOOLS.items():
        output = {'type': 'string', 'maxLength': 100} if name == 'calculator' else {'type': 'array', 'maxItems': 2, 'items': passage}
        result.append({'name': name, 'description': spec.description,
                       'inputSchema': {'type': 'object', 'properties': {spec.argument: {'type': 'string', 'minLength': 1, 'maxLength': spec.maximum}},
                                       'required': [spec.argument], 'additionalProperties': False},
                       'outputSchema': {'type': 'object', 'properties': {'result': output}, 'required': ['result'], 'additionalProperties': False},
                       'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}})
    return result


def checked_output(name, value):
    try:
        normalized = normalize_output(name, value)
        if normalized != value:
            raise ValueError('Unexpected output shape.')
        if name == 'calculator':
            if not re.fullmatch(r'-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?', value):
                raise ValueError('Non-numeric result.')
            number = Decimal(value)
            if not number.is_finite() or abs(number) > 10**15:
                raise ValueError('Nonfinite or excessive result.')
        return normalized
    except (ValueError, TypeError, InvalidOperation, ArithmeticError):
        raise MCPError('mcp_invalid_output') from None


def tool_result(name, output):
    payload = {'result': checked_output(name, output)}
    return {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=True, allow_nan=False)}],
            'structuredContent': payload, 'isError': False}


def unpack_result(name, result):
    if type(result) is not dict:
        raise MCPError('mcp_invalid_output')
    if result.get('isError') is True:
        raise MCPError('mcp_tool_error')
    if set(result) != {'content', 'structuredContent', 'isError'} or result['isError'] is not False:
        raise MCPError('mcp_invalid_output')
    payload, content = result['structuredContent'], result['content']
    if type(payload) is not dict or set(payload) != {'result'} or type(content) is not list or len(content) != 1:
        raise MCPError('mcp_invalid_output')
    item = content[0]
    if type(item) is not dict or set(item) != {'type', 'text'} or item['type'] != 'text' or not isinstance(item['text'], str):
        raise MCPError('mcp_invalid_output')
    try:
        if decode(item['text'].encode('utf-8')) != payload:
            raise MCPError('mcp_invalid_output')
    except (MCPError, UnicodeError):
        raise MCPError('mcp_invalid_output') from None
    return checked_output(name, payload['result'])
