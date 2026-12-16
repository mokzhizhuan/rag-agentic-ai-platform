"""Closed, versioned sequential workflow contract; no model-selected code or destinations."""
import hashlib
import json
from ai_frameworks.langgraph_agent.security import safe_text

SCHEMA = 1
TEMPLATES = {
    'knowledge-research': ['retrieve', 'synthesize'],
    'document-analysis': ['retrieve', 'synthesize', 'evaluate'],
    'approved-investigation': ['retrieve', 'approve', 'synthesize'],
    'quality-evaluation': ['retrieve', 'approve', 'synthesize', 'evaluate'],
}


def definition(value):
    if type(value) is not dict or type(value.get('schema')) is not int:
        raise ValueError('Invalid workflow definition.')

    schema = value['schema']

    if schema == 1:
        if set(value) != {'schema', 'steps'}:
            raise ValueError('Invalid workflow definition.')

    elif schema == 2:
        if set(value) != {'schema', 'steps', 'engine', 'provider'}:
            raise ValueError('Invalid workflow definition.')

        from ai_frameworks.capabilities import ENGINES

        if type(value['engine']) is not str or value['engine'] not in ENGINES:
            raise ValueError('Unsupported workflow engine.')

        if value['provider'] != 'ollama':
            raise ValueError('Local workflow provider required.')

    else:
        raise ValueError('Unsupported workflow schema.')

    steps = value['steps']

    if type(steps) is not list or steps not in TEMPLATES.values():
        raise ValueError('Unsupported workflow sequence.')

    result = {'schema': schema, 'steps': list(steps)}

    if schema == 2:
        result.update(engine=value['engine'], provider='ollama')

    return result


def execution_selection(value):
    spec = definition(value)

    return {
        'engine': spec.get('engine', 'custom'),
        'provider': spec.get('provider', 'ollama'),
    }


def inputs(value):
    if type(value) is not dict or not {'question'} <= set(value) or set(value) - {'question', 'document_ids'}:
        raise ValueError('Invalid workflow input.')
    question = safe_text(value['question'], 1000, minimum=2)
    ids = value.get('document_ids')
    if ids is not None and (type(ids) is not list or not 1 <= len(ids) <= 20 or any(type(x) is not int or not 1 <= x <= 2147483647 for x in ids) or len(set(ids)) != len(ids)):
        raise ValueError('Invalid document scope.')
    return {'question': question, 'document_ids': sorted(ids) if ids is not None else None}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode('ascii')).hexdigest()
