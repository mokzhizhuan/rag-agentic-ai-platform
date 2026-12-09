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
    if type(value) is not dict or set(value) != {'schema', 'steps'} or type(value['schema']) is not int or value['schema'] != SCHEMA:
        raise ValueError('Invalid workflow definition.')
    steps = value['steps']
    if type(steps) is not list or steps not in TEMPLATES.values():
        raise ValueError('Unsupported workflow sequence.')
    return {'schema': SCHEMA, 'steps': list(steps)}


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
