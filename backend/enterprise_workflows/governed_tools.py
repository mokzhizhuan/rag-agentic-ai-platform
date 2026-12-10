"""Closed Phase 16.5 read-only contracts. Identity and scope come from the run."""
from dataclasses import dataclass
from types import MappingProxyType
from ai_frameworks.langgraph_agent.security import safe_text, safe_owner, numeric_output
from .validation import digest

@dataclass(frozen=True)
class Tool:
    transports: tuple
    timeout_seconds: int

TOOLS = MappingProxyType({
    'calculator': Tool(('native', 'mcp'), 10),
    'knowledge_search': Tool(('native',), 180),
    'document_metadata': Tool(('native',), 10),
})
MAX_TOOLS = 3
POLICY = 'enterprise-readonly-tools-v1'


def validate_call(name, transport, arguments):
    if type(name) is not str or name not in TOOLS or type(transport) is not str or transport not in TOOLS[name].transports:
        raise ValueError('Unsupported tool or transport.')
    if type(arguments) is not dict:
        raise ValueError('Invalid tool arguments.')
    if name == 'calculator':
        if set(arguments) != {'expression'}:
            raise ValueError('Invalid calculator arguments.')
        expression = safe_text(arguments['expression'], 200, multiline=False)
        # Inspect syntax only; do not calculate before approval.
        import ast
        from ai_frameworks.langgraph_agent.tools import OPERATORS, UNARY_OPERATORS
        try:
            tree = ast.parse(expression, mode='eval')
            def check(node, depth=0):
                if depth > 20:
                    raise ValueError()
                if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                    return
                if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
                    check(node.left, depth+1); check(node.right, depth+1); return
                if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY_OPERATORS:
                    check(node.operand, depth+1); return
                raise ValueError()
            check(tree.body)
        except (ArithmeticError, SyntaxError, ValueError, RecursionError):
            raise ValueError('Invalid arithmetic expression.') from None
        return {'expression': expression}
    if arguments:
        raise ValueError('Scope and question are server-bound.')
    return {}


def catalog():
    return {'policy': POLICY, 'runtime_verified': False, 'max_calls': MAX_TOOLS,
            'tools': [{'name': name, 'transports': list(spec.transports),
                       'read_only': True, 'approval_required': True,
                       'timeout_seconds': spec.timeout_seconds,
                       'timeout_kind': 'subprocess_for_mcp_only' if name == 'calculator' else 'cooperative_boundary'}
                      for name, spec in TOOLS.items()]}


def scope(owner, data):
    from knowledge.embeddings import config
    from knowledge.document_scope import validate_document_scope
    from .runtime_contracts import normalize_inputs
    safe_owner(owner)
    data = normalize_inputs(data)
    provider, model = config()
    if provider != 'ollama':
        raise ValueError('Local embeddings required.')
    validate_document_scope(owner, data['document_ids'], provider, model)
    return data


def metadata(owner, data):
    from knowledge.models import KnowledgeDocument
    from knowledge.embeddings import config
    provider, model = config()
    rows = list(KnowledgeDocument.objects.filter(pk__in=data['document_ids'], owner_sub=owner,
        status='ready', embedding_provider=provider, embedding_model=model).order_by('pk').values('id','chunk_count','byte_size'))
    if [r['id'] for r in rows] != data['document_ids']:
        raise ValueError('Document scope changed.')
    return rows


def check_output(step, output, owner, data):
    name = step['tool']
    if name == 'calculator':
        from ai_frameworks.langgraph_agent.tools import calculate
        if numeric_output(output) != calculate(step['arguments']['expression']):
            raise ValueError('Calculator result mismatch.')
    elif name == 'knowledge_search':
        from .runtime_contracts import validate_references
        from .adapters import registry
        validate_references(output, data['document_ids'])
        registry(owner, output, data['document_ids'])
    elif name == 'document_metadata':
        if type(output) is not list or any(type(r) is not dict or set(r)!={'id','chunk_count','byte_size'} or any(type(v) is not int or v<0 for v in r.values()) for r in output) or output != metadata(owner, data):
            raise ValueError('Metadata changed.')
    else:
        raise ValueError('Unsupported tool.')
    return output


def execute(step, owner, data, *, cancelled):
    args = validate_call(step['tool'], step['transport'], step['arguments'])
    data = scope(owner, data)
    if cancelled() is not False:
        raise ValueError('Tool cancelled.')
    name = step['tool']
    from time import monotonic
    started = monotonic()
    if name == 'calculator':
        if step['transport'] == 'mcp':
            from ai_frameworks.langgraph_agent.mcp_local.client import call_tool
            output = call_tool(name, args, owner, cancelled=cancelled)
        else:
            from ai_frameworks.langgraph_agent.tools import calculate
            output = calculate(args['expression'])
    elif name == 'knowledge_search':
        from .adapters import retrieve
        output = retrieve(owner, data)
    else:
        output = metadata(owner, data)
    if cancelled() is not False:
        raise ValueError('Tool cancelled.')
    if monotonic()-started > TOOLS[name].timeout_seconds:
        raise ValueError('Tool duration exceeded.')
    scope(owner, data)
    return check_output(step, output, owner, data)


def record(run, step, output):
    body = {'policy': POLICY, 'step_id': step['id'], 'tool': step['tool'],
            'transport': step['transport'], 'output': output,
            'approval_digest': run.approval_binding['binding_digest'],
            'call_digest': digest([str(run.pk), run.owner_sub, run.inputs, step])}
    return {**body, 'result_digest': digest(body)}


def verify_results(run):
    data = scope(run.owner_sub, run.inputs)
    completed = [s for s in run.definition['steps'][:run.cursor] if s['type']=='tool']
    if type(run.tool_results) is not list or len(run.tool_results) != len(completed) or len(completed)>MAX_TOOLS:
        raise ValueError('Invalid tool result count.')
    for step, row in zip(completed, run.tool_results):
        if type(row) is not dict or 'output' not in row or row != record(run, step, row['output']):
            raise ValueError('Invalid tool result binding.')
        check_output(step, row['output'], run.owner_sub, data)
    return True


def lock_results(run, extra=None):
    from .publication import lock_evidence
    # Each retrieval output is bounded independently; use the same owner/scope locks.
    for row in [*run.tool_results, *([] if extra is None else [extra])]:
        if row['tool'] == 'knowledge_search':
            lock_evidence(run.owner_sub, row['output'], run.inputs['document_ids'])
