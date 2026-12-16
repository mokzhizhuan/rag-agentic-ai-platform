"""Closed read-only registry. Model arguments never contain owner or document scope."""
from dataclasses import dataclass
from types import MappingProxyType
import math
import os
from ..security import safe_text, safe_owner, numeric_output
from ..execution_security import require_not_cancelled

@dataclass(frozen=True)
class ToolSpec:
    argument: str
    maximum: int
    description: str

TOOLS = MappingProxyType({
    'calculator': ToolSpec('expression', 200, 'Arithmetic only: + - * / % and parentheses.'),
    'knowledge_search': ToolSpec('question', 1000, 'Search the authenticated owner’s indexed documents.'),
})

class InvalidDecision(ValueError):
    pass

def validate_arguments(name, arguments):
    if not isinstance(name, str) or name not in TOOLS:
        raise InvalidDecision('Unknown tool.')
    spec = TOOLS[name]
    if type(arguments) is not dict or set(arguments) != {spec.argument}:
        raise InvalidDecision('Invalid tool arguments.')
    value = arguments[spec.argument]
    try:
        return {spec.argument: safe_text(value, spec.maximum)}
    except ValueError:
        raise InvalidDecision('Invalid tool argument.') from None

def dispatch_native(name, arguments, owner):
    """Existing local implementations; also called by the trusted MCP server."""
    args = validate_arguments(name, arguments)
    safe_owner(owner)
    from ..tools import calculate, knowledge_search
    if name == 'calculator':
        return calculate(args['expression'])
    from knowledge.embeddings import config
    if config()[0] != 'ollama':
        raise ValueError('Advanced knowledge search requires local embeddings.')
    from ..performance import agent_embedding
    with agent_embedding(owner):
        return knowledge_search(args['question'], owner)

def configured_transport():
    value = os.getenv('RAG_AGENT_TOOL_TRANSPORT', 'native').strip().lower()
    if value not in ('native', 'mcp'):
        from ..mcp_local.protocol import MCPError
        raise MCPError('mcp_config_error')
    return value


def dispatch(name, arguments, owner, *, cancelled=None, diagnostics=None):
    """Host-controlled transport; no model-selected transport or fallback."""
    if diagnostics is not None:
        diagnostics.clear()
    args = validate_arguments(name, arguments)
    safe_owner(owner)
    if configured_transport() == 'native':
        require_not_cancelled(cancelled)
        raw = dispatch_native(name, args, owner)
        require_not_cancelled(cancelled)
        output = normalize_output(name, raw)
        if name == 'knowledge_search':
            from ..mcp_local.client import verify_scope
            from ..performance import measured
            with measured('scope_recheck_ms'):
                verify_scope(output, owner)
        require_not_cancelled(cancelled)
        return output
    from ..mcp_local.client import call_tool
    from ..mcp_local.protocol import MCPError
    if diagnostics is not None:
        diagnostics['tool_transport'] = 'mcp'
    try:
        return call_tool(name, args, owner, cancelled=cancelled)
    except MCPError as exc:
        if diagnostics is not None:
            diagnostics['tool_error_code'] = exc.code
        raise


def normalize_output(name, output):
    if name == 'calculator':
        return numeric_output(output)
    if name != 'knowledge_search' or type(output) is not list or len(output)>20:
        raise ValueError('Invalid retrieval output.')
    result = []
    seen = set()
    for p in output[:2]:
        if type(p) is not dict or set(p)!={'document_id','chunk_index','page','similarity','text','filename'}:
            raise ValueError('Invalid passage.')
        doc, index, page = p.get('document_id'), p.get('chunk_index'), p.get('page')
        score = p.get('similarity')
        if (type(doc) is not int or doc <= 0 or type(index) is not int or index < 0
            or (page is not None and (type(page) is not int or page < 0))
            or type(score) not in (int,float) or not -1 <= score <= 1 or not math.isfinite(score)
            or not isinstance(p.get('text'), str) or not isinstance(p.get('filename'), str)):
            raise ValueError('Invalid passage.')
        key = (doc, index)
        if key in seen:
            raise ValueError('Duplicate selected evidence.')
        seen.add(key)
        # Inspect the selected full passage before truncation. Reject rather
        # than alter evidence, so citations still identify exact source text.
        safe_text(p['text'], 65536)
        safe_text(p['filename'], 4096, multiline=False)
        result.append(dict(document_id=doc, chunk_index=index, page=page,
                           similarity=score, filename=p['filename'][:150], text=p['text'][:800]))
    return result
